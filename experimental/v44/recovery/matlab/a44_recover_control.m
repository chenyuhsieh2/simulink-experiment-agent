% Read only the previously saved MAT. No project/model opening, no simulation.
try
    raw=getenv('A44_RECOVERY_RAW');
    out=getenv('A44_RECOVERY_OUT');
    expectedModel=getenv('A44_RECOVERY_MODEL');
    assert(strcmp(version('-release'),'2024b'),'MATLAB R2024b required.');
    assert(isfile(raw)&&isfolder(out),'Missing verified raw MAT / recovery destination.');
    assert(~isfile(fullfile(out,'recovered_signals.json')),'Refusing to overwrite existing recovery output.');
    d=load(raw,'simOut','scenarioName','scenarioVariantName','targetLongitudinalOffsetMeters', ...
        'elapsedSeconds','modelFile','solverName','stopTimeSetting','simulationMode');
    assert(all(isfield(d,{'simOut','scenarioName','scenarioVariantName','targetLongitudinalOffsetMeters', ...
        'elapsedSeconds','modelFile','solverName','stopTimeSetting','simulationMode'})),'Missing saved simulation provenance.');
    assert(isa(d.simOut,'Simulink.SimulationOutput'),'Unexpected MAT result type.');
    assert(string(d.scenarioName)=="scenario_06_AEB_CCRb_6_initialGap_12m" && ...
        string(d.scenarioVariantName)=="a44_scenario06_gap_variant" && ...
        isequal(double(d.targetLongitudinalOffsetMeters),0),'Wrong recovered scenario or offset.');
    assert(strcmpi(char(d.modelFile),expectedModel),'Wrong stored source model path.');
    assert(string(d.solverName)=="ode45"&&string(d.stopTimeSetting)=="inf"&& ...
        string(d.simulationMode)=="normal",'Unexpected stored model settings.');
    assert(isscalar(d.elapsedSeconds)&&isfinite(d.elapsedSeconds)&&abs(d.elapsedSeconds-62.441881)<1e-6, ...
        'Saved simulation elapsed time disagrees with the raw-save log.');
    ex=d.simOut.SimulationMetadata.ExecutionInfo;
    assert(isempty(ex.ErrorDiagnostic)&&strcmp(ex.StopEvent,'ModelStop')&& ...
        contains(string(ex.StopEventDescription),'AEBTestBench/Metrics Assessment/Stop Simulation'), ...
        'Saved output does not contain the expected successful model stop.');
    ds=d.simOut.get('logsout');
    assert(isa(ds,'Simulink.SimulationData.Dataset'),'Missing logsout dataset.');
    names=["yaw_rate","steering_angle","ego_velocity","ego_acceleration","aeb_status","TTC","headway","collision"];
    template=struct('name',"",'unit',"",'time_unit',"",'time',[],'values',[],'source_block',"");
    series=repmat(template,1,numel(names));
    listed=ds.getElementNames;
    for k=1:numel(names)
        name=names(k);
        assert(sum(strcmp(listed,char(name)))==1,'Missing or ambiguous signal %s',char(name));
        sig=ds.getElement(char(name));
        ts=sig.Values;
        assert(isa(ts,'timeseries')&&(isnumeric(ts.Data)||islogical(ts.Data))&&isreal(ts.Data)&& ...
            numel(ts.Data)==numel(ts.Time)&&~isempty(ts.Time),'Malformed signal %s',char(name));
        t=double(ts.Time(:)); y=double(ts.Data(:));
        assert(all(isfinite(t))&&all(isfinite(y))&&all(diff(t)>=0),'Nonfinite or unordered signal %s',char(name));
        if name=="collision",assert(all(ismember(y,[0 1])),'Bad collision coding.');end
        if name=="aeb_status",assert(all(y==fix(y)),'Bad AEB status coding.');end
        u=a44_unit(ts.DataInfo.Units);tu=a44_unit(ts.TimeInfo.Units);
        assert(any(strcmpi(tu,["s","second","seconds"])),'Unknown time unit.');
        series(k)=struct('name',name,'unit',u,'time_unit',tu,'time',t,'values',y, ...
            'source_block',string(getBlock(sig.BlockPath,1)));
        fprintf('A44_RECOVER_READ %s %d samples\n',char(name),numel(t));
    end
    result=struct('schema_version',"a44-recovery-v1",'matlab_release',string(version('-release')), ...
        'scenario_function',string(d.scenarioName),'variant_function',string(d.scenarioVariantName), ...
        'offset_m',double(d.targetLongitudinalOffsetMeters),'original_sim_elapsed_seconds',d.elapsedSeconds, ...
        'model_file',string(d.modelFile),'solver',string(d.solverName),'stop_time_setting',string(d.stopTimeSetting), ...
        'simulation_mode',string(d.simulationMode),'stop_event',string(ex.StopEvent), ...
        'stop_description',string(ex.StopEventDescription),'warning_count',numel(ex.WarningDiagnostics), ...
        'sim_called_during_recovery',false,'series',series);
    path=fullfile(out,'recovered_signals.json');
    a44_write(path,jsonencode(result));
    % Independent round trip of the JSON file back against the MAT-derived doubles.
    saved=jsondecode(fileread(path));
    assert(numel(saved.series)==8,'Recovered JSON signal count mismatch.');
    for k=1:numel(series)
        b=saved.series(k);
        assert(string(b.name)==series(k).name&&string(b.unit)==series(k).unit&& ...
            string(b.time_unit)==series(k).time_unit&&string(b.source_block)==series(k).source_block, ...
            'Recovered JSON metadata mismatch.');
        t=series(k).time;y=series(k).values;tt=double(b.time(:));yy=double(b.values(:));
        assert(isequal(size(t),size(tt))&&isequal(size(y),size(yy))&&all(isfinite(tt))&&all(isfinite(yy)), ...
            'Recovered JSON sample mismatch.');
        assert(all(abs(tt-t)<=1e-12.*max(1,abs(t)))&&all(abs(yy-y)<=1e-12.*max(1,abs(y))), ...
            'Recovered JSON numeric round trip failed.');
    end
    receipt=struct('schema_version',"a44-recovery-v1",'status',"MAT_READ_AND_JSON_VERIFIED", ...
        'verified_signals',8,'sim_called_during_recovery',false,'raw_input',string(raw));
    a44_write(fullfile(out,'matlab_recovery_receipt.json'),jsonencode(receipt,'PrettyPrint',true));
    fprintf('A44_RECOVERY_SUCCESS 8/8 MAT->JSON round trips; no simulation.\n');
catch ME
    fprintf(2,'A44_RECOVERY_ERROR\n%s\n',getReport(ME,'extended','hyperlinks','off'));
    rethrow(ME)
end

function u=a44_unit(raw)
u="unrecorded";
if isa(raw,'Simulink.SimulationData.Unit'),raw=raw.Name;end
if ischar(raw)||isstring(raw)
    v=string(raw);
    if isscalar(v)&&~ismissing(v)&&strlength(strtrim(v))>0,u=strtrim(v);end
end
end

function a44_write(path,content)
fid=fopen(path,'w','n','UTF-8');
assert(fid~=-1,'Cannot create recovery JSON.');
cleanup=onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s\n',char(content));
end
