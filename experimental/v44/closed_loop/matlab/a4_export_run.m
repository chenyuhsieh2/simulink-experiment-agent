function result = a4_export_run(rawFile, runDir, id)
% A4_EXPORT_RUN v1.0.0: single-run extraction adapted from the locally
% validated a4_analyze_baselines.m. Does not open or simulate a model.
% The same 8 signals, metadata, export/round-trip and stop checks are used.
id=string(id);
assert(isscalar(id) && any(id==["06","07"]),'Unsupported scenario.');
assert(isfile(rawFile) && isfolder(runDir),'Missing raw file or run directory.');
if id=="06"
    expectedName="scenario_06_AEB_CCRb_6_initialGap_12m";
else
    expectedName="scenario_07_AEB_CCRb_6_initialGap_40m";
end
names=["yaw_rate";"steering_angle";"ego_velocity";"ego_acceleration"; ...
    "aeb_status";"TTC";"headway";"collision"];
assert(~isfolder(fullfile(runDir,char("scenario"+id))), ...
    'Single-run analysis output already exists.');
[S,R,A,~]=collectOne(rawFile,runDir,runDir,id,expectedName,names);
assert(all(S.ExportCheck=="MATCH"),'CSV round-trip verification failed.');
disp(R)
disp(A)
result=struct();
result.schema_version="a4-runner-preflight-v1";
result.status="COMPLETED";
result.scenario_id=id;
result.scenario_function=expectedName;
result.matlab_release=string(version('-release'));
result.raw_file="scenario"+id+"_raw.mat";
result.analysis_dir="scenario"+id;
result.signal_count=height(S);
result.csv_verified_count=sum(S.ExportCheck=="MATCH");
result.wall_clock_seconds=R.WallClockSec;
result.last_logged_sample_seconds=R.LastLoggedSampleSec;
result.stop_event=R.StopEvent;
result.stop_description=R.StopDescription;
result.warning_count=R.WarningCount;
result.first_nonzero_aeb_status_seconds=R.FirstNonzeroAEBStatusSec;
result.collision_nonzero_samples=R.CollisionNonzeroSamples;
result.collision_total_samples=R.CollisionTotalSamples;
result.final_velocity_raw=R.FinalVelocityRaw;
writeText(fullfile(runDir,'simulation_result.json'), ...
    jsonencode(result,'PrettyPrint',true));
end

function [S,R,A,series] = collectOne(rawFile, inputDir, outDir, id, expectedName, names)
% Extract a fixed allowlist of signals from a trusted, locally generated MAT.
d = load(rawFile,'simOut','scenarioName','elapsedSeconds');
assert(isfield(d,'simOut') && isfield(d,'scenarioName') && ...
    isfield(d,'elapsedSeconds'), 'The MAT file lacks required variables.');
assert(isa(d.simOut,'Simulink.SimulationOutput'), 'Unexpected simOut type.');
assert(isscalar(string(d.scenarioName)) && string(d.scenarioName)==expectedName, ...
    'Unexpected scenario name in input MAT.');
assert(isnumeric(d.elapsedSeconds) && isscalar(d.elapsedSeconds) && ...
    isfinite(d.elapsedSeconds) && d.elapsedSeconds>0, 'Invalid elapsed time.');

meta = d.simOut.SimulationMetadata;
ex = meta.ExecutionInfo;
ti = meta.TimingInfo;
assert(isempty(ex.ErrorDiagnostic), 'Simulation has an error diagnostic.');
assert(strcmp(ex.StopEvent,'ModelStop') && ...
    contains(string(ex.StopEventDescription),'AEBTestBench/Metrics Assessment/Stop Simulation'), ...
    'Unexpected simulation termination; inspect before comparing.');
ds = d.simOut.get('logsout');
assert(isa(ds,'Simulink.SimulationData.Dataset'),'logsout is not a Dataset.');
loggedNames = ds.getElementNames;
dest = fullfile(outDir,char("scenario"+id));
[ok,msg] = mkdir(dest);
assert(ok, '%s',msg);

n = numel(names);
Scenario = repmat(id,n,1);
Signal = names;
Unit = repmat("unrecorded",n,1);
TimeUnit = Unit;
Samples = zeros(n,1);
StartTime = nan(n,1); EndTime = StartTime;
MinFinite = StartTime; MaxFinite = StartTime;
InitialValue = StartTime; FinalValue = StartTime;
PeakAbsFinite = StartTime; SampleRMSFinite = StartTime;
NonFiniteCount = zeros(n,1);
SourceBlockFirstLevel = strings(n,1);
ExistingCSVCheck = repmat("NOT_PRESENT",n,1);
ExportCheck = strings(n,1);
series = cell(n,1);

for k=1:n
    name = char(names(k));
    assert(sum(strcmp(loggedNames,name))==1,'Missing or ambiguous signal: %s',name);
    sig = ds.getElement(name);
    ts = sig.Values;
    assert(isa(ts,'timeseries'), 'Not a timeseries: %s',name);
    assert((isnumeric(ts.Data) || islogical(ts.Data)) && isreal(ts.Data) && ...
        numel(ts.Time)==numel(ts.Data) && ~isempty(ts.Time), ...
        'Not a nonempty scalar numeric time series: %s',name);
    t = double(ts.Time(:)); y = double(ts.Data(:));
    assert(all(isfinite(t)) && all(diff(t)>=0),'Invalid time axis: %s',name);
    Unit(k) = unitName(ts.DataInfo.Units);
    TimeUnit(k) = unitName(ts.TimeInfo.Units);
    assert(any(strcmpi(TimeUnit(k),["seconds","second","s"])), ...
        'Time unit is unknown or not seconds: %s',name);
    Samples(k)=numel(t); StartTime(k)=t(1); EndTime(k)=t(end);
    InitialValue(k)=y(1); FinalValue(k)=y(end);
    finite = y(isfinite(y));
    NonFiniteCount(k)=sum(~isfinite(y));
    if ~isempty(finite)
        MinFinite(k)=min(finite); MaxFinite(k)=max(finite);
        PeakAbsFinite(k)=max(abs(finite));
        SampleRMSFinite(k)=sqrt(mean(finite.^2));
    end
    SourceBlockFirstLevel(k)=string(getBlock(sig.BlockPath,1));
    T=table(t,y,'VariableNames',{'Time','RawValue'});
    file=fullfile(dest,[name '.csv']);
    writetable(T,file);
    validateCSV(file,t,y);
    ExportCheck(k)="MATCH";
    prior=fullfile(inputDir,[name '.csv']);
    if isfile(prior)
        validateCSV(prior,t,y);
        ExistingCSVCheck(k)="MATCH";
    end
    series{k}=T;
    fprintf('Scenario %s | %s | %d samples | %s\n',char(id),name, ...
        Samples(k),char(Unit(k)));
end

S=table(Scenario,Signal,Unit,TimeUnit,Samples,StartTime,EndTime, ...
    MinFinite,MaxFinite,NonFiniteCount,InitialValue,FinalValue, ...
    PeakAbsFinite,SampleRMSFinite,SourceBlockFirstLevel,ExistingCSVCheck,ExportCheck);
writetable(S,fullfile(dest,'signal_summary.csv'));

% Nonfinite auxiliary values remain in the raw CSV and are counted. Reject
% invalid core, AEB status, or collision samples as acceptance criteria.
requiredFinite=ismember(names,["yaw_rate","steering_angle","ego_velocity","aeb_status","collision"]);
assert(all(NonFiniteCount(requiredFinite)==0), ...
    'Nonfinite values in a required core or status signal; inspect exported data.');

status=series{names=="aeb_status"};
assert(all(status.RawValue==fix(status.RawValue)), 'AEB status is not integral.');
ix=find([true; diff(status.RawValue)~=0]);
A=table(repmat(id,numel(ix),1),status.Time(ix),status.RawValue(ix), ...
    'VariableNames',{'Scenario','TimeSeconds','AEBStatus'});
writetable(A,fullfile(dest,'aeb_transitions.csv'));
firstNonzero=find(status.RawValue~=0,1);
firstNonzeroTime=NaN;
if ~isempty(firstNonzero)
    firstNonzeroTime=status.Time(firstNonzero);
end

coll=series{names=="collision"};
assert(all(ismember(coll.RawValue,[0 1])),'Unexpected collision signal coding.');
v=series{names=="ego_velocity"};
R=table(id,string(d.scenarioName),string(rawFile),double(d.elapsedSeconds), ...
    ti.InitializationElapsedWallTime,ti.ExecutionElapsedWallTime, ...
    ti.TerminationElapsedWallTime,ti.TotalElapsedWallTime,max(EndTime), ...
    string(ex.StopEvent),string(ex.StopEventDescription),numel(ex.WarningDiagnostics), ...
    firstNonzeroTime,MinFinite(names=="TTC"),MinFinite(names=="headway"), ...
    MinFinite(names=="ego_acceleration"),v.RawValue(1),v.RawValue(end), ...
    sum(coll.RawValue~=0),numel(coll.RawValue), ...
    'VariableNames',{'Scenario','ScenarioFunction','RawMatPath','WallClockSec', ...
    'InitializationSec','ExecutionSec','TerminationSec','SimulinkTotalSec', ...
    'LastLoggedSampleSec','StopEvent','StopDescription','WarningCount', ...
    'FirstNonzeroAEBStatusSec','MinFiniteTTCRaw','MinFiniteHeadwayRaw', ...
    'MinFiniteAccelerationRaw','InitialVelocityRaw','FinalVelocityRaw', ...
    'CollisionNonzeroSamples','CollisionTotalSamples'});
writetable(R,fullfile(dest,'run_summary.csv'));

metadata = sprintf(['Original MAT: %s\nScenario: %s\nAnalysis MATLAB release: %s\n' ...
    'Original outer wall seconds: %.9f\n\nOriginal model info:\n%s\n' ...
    '\nOriginal execution info:\n%s\nOriginal timing info:\n%s\n'], ...
    rawFile,char(expectedName),version('-release'),d.elapsedSeconds, ...
    evalc('disp(meta.ModelInfo)'),evalc('disp(ex)'),evalc('disp(ti)'));
writeText(fullfile(dest,'metadata.txt'),metadata);

end

function u=unitName(raw)
u="unrecorded";
if isa(raw,'Simulink.SimulationData.Unit')
    raw=raw.Name;
end
if ischar(raw) || isstring(raw)
    v=string(raw);
    if isscalar(v) && ~ismissing(v) && strlength(strtrim(v))>0
        u=strtrim(v);
    end
end
end

function validateCSV(path,t,y)
T=readtable(path);
assert(isequal(T.Properties.VariableNames,{'Time','RawValue'}), ...
    'Unexpected CSV header: %s',path);
assert(height(T)==numel(t) && isnumeric(T.Time) && isnumeric(T.RawValue), ...
    'Unexpected CSV dimensions or types: %s',path);
assert(sameNumeric(double(T.Time(:)),t) && sameNumeric(double(T.RawValue(:)),y), ...
    'CSV values differ from original MAT: %s',path);
end

function ok=sameNumeric(a,b)
% Exact NaN/Inf pattern and sign; tolerance for finite CSV round-trips.
ok=false;
if ~isequal(size(a),size(b)), return; end
if ~isequal(isnan(a),isnan(b)) || ~isequal(isinf(a),isinf(b)), return; end
infMask=isinf(a);
if ~isequal(a(infMask),b(infMask)), return; end
finite=isfinite(b);
ok=all(abs(a(finite)-b(finite))<=1e-12.*max(1,abs(b(finite))));
end

function writeText(path,content)
fid=fopen(path,'w','n','UTF-8');
assert(fid~=-1,'Cannot create file: %s',path);
cleanup=onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s\n',char(content));
end
