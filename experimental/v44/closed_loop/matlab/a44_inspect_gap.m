% A44 closed-loop entry: verified geometry and helper binding, optional sim().
% Only the dedicated local CLI selects full simulation; no official source saves.
% The generated scenario exists only under the unique run evidence directory.
try
    a44_version="a44-binding-preflight-v2";
    a44_root=getenv('A44_EXAMPLE_ROOT');
    a44_run=getenv('A44_RUN_DIR');
    a44_delta=str2double(getenv('A44_GAP_DELTA'));
    a44_full=strcmp(getenv('A44_FULL_SIMULATION'),'1');
    a44_baseName="scenario_06_AEB_CCRb_6_initialGap_12m";
    a44_variantName="a44_scenario06_gap_variant";
    a44_variantDir=fullfile(a44_run,'variant_src');
    a44_bindingDir=fullfile(a44_run,'binding_src');
    a44_binding=fullfile(a44_bindingDir,char(a44_baseName+".m"));
    a44_projectRoot=fullfile(a44_root,'AutonomousEmergencyBraking');
    a44_scenarioDir=fullfile(a44_root,'AEBTestScenarios','AutonomousEmergencyBraking');
    a44_model=fullfile(a44_projectRoot,'TestBench','AEBTestBench.slx');
    a44_helper=fullfile(a44_projectRoot,'TestBench','helperSLAEBSetup.m');
    a44_orig=fullfile(a44_scenarioDir,char(a44_baseName+".m"));
    a44_generated=fullfile(a44_variantDir,char(a44_variantName+".m"));
    a44_tol=1e-7;
    assert(strcmp(version('-release'),'2024b'),'MATLAB R2024b required.');
    assert(any(a44_delta==[0 2 5]),'Offset not allowlisted.');
    assert(isfile(a44_model)&&isfile(a44_helper)&&isfile(a44_orig)&&isfile(a44_generated)&&isfile(a44_binding), ...
        'Missing required official/variant source.');
    assert(~isfile(fullfile(a44_run,'geometry_result.json')),'Refusing to overwrite geometry evidence.');

    fprintf('A44_START delta_m=%d full_simulation=%d\n',a44_delta,a44_full);
    a44_project=openProject(a44_projectRoot); %#ok<NASGU>
    addpath(a44_scenarioDir,'-begin');
    addpath(a44_variantDir,'-begin');
    assert(strcmpi(which('AEBTestBench.slx'),a44_model),'Unexpected model path.');
    assert(strcmpi(which('helperSLAEBSetup'),a44_helper),'Unexpected helper path.');
    assert(strcmpi(which(char(a44_baseName)),a44_orig),'Unexpected base scenario path.');
    assert(strcmpi(which(char(a44_variantName)),a44_generated),'Unexpected variant path.');

    [a44_base,a44_baseEgo]=feval(char(a44_baseName));
    [a44_variant,a44_variantEgo]=feval(char(a44_variantName));
    assert(numel(a44_base.Actors)==2 && numel(a44_variant.Actors)==2,'Unexpected number of actors.');
    a44_bActors=a44_base.Actors;
    a44_vActors=a44_variant.Actors;
    a44_bNames=string({a44_bActors.Name});
    a44_vNames=string({a44_vActors.Name});
    assert(isequal(a44_bNames,a44_vNames),'Actor order/name differs.');
    a44_egoIndex=find(a44_bNames=="Vehicle UnderTest");
    a44_targetIndex=find(a44_bNames=="Global Vehicle Target");
    assert(isscalar(a44_egoIndex)&&isscalar(a44_targetIndex),'Unknown vehicle identities.');
    assert(a44_base.Actors(a44_egoIndex).ActorID==a44_baseEgo.ActorID && ...
        a44_variant.Actors(a44_egoIndex).ActorID==a44_variantEgo.ActorID,'Ego vehicle identity mismatch.');
    assert(all([a44_bActors.ActorID]==[a44_vActors.ActorID]),'Actor IDs differ.');
    assert(abs(a44_base.StopTime-7.2)<a44_tol && abs(a44_variant.StopTime-a44_base.StopTime)<a44_tol, ...
        'Scenario stop times differ.');
    assert(abs(a44_base.SampleTime-0.05)<a44_tol && abs(a44_variant.SampleTime-a44_base.SampleTime)<a44_tol, ...
        'Sample times differ.');
    a44_bE=a44_base.Actors(a44_egoIndex);
    a44_bT=a44_base.Actors(a44_targetIndex);
    a44_vE=a44_variant.Actors(a44_egoIndex);
    a44_vT=a44_variant.Actors(a44_targetIndex);
    assert(max(abs(a44_bE.Position-[20 0 0]))<a44_tol && ...
        max(abs(a44_bT.Position-[36.7 0 0]))<a44_tol,'Unexpected initial base positions.');
    assert(max(abs(a44_vE.Position-a44_bE.Position))<a44_tol,'Ego initial position changed.');
    assert(max(abs(a44_vT.Position-a44_bT.Position-[a44_delta 0 0]))<a44_tol,'Wrong initial target shift.');
    a44_baseDx=a44_bT.Position(1)-a44_bE.Position(1);
    a44_variantDx=a44_vT.Position(1)-a44_vE.Position(1);
    a44_initialShift=a44_vT.Position(1)-a44_bT.Position(1);
    % These are actor reference-point longitudinal separations, not sensor headway/bumper gap.
    assert(abs(a44_baseDx-16.7)<a44_tol && abs(a44_variantDx-(16.7+a44_delta))<a44_tol, ...
        'Reference point separation differs from intended configuration.');
    for a44_k=1:2
        a44_ba=a44_base.Actors(a44_k);a44_va=a44_variant.Actors(a44_k);
        assert(max(abs([a44_ba.Length a44_ba.Width a44_ba.Height]- ...
                       [a44_va.Length a44_va.Width a44_va.Height]))<a44_tol,'Vehicle dimensions changed.');
        assert(a44_ba.ClassID==a44_va.ClassID,'Actor class changed.');
    end

    % Independently advance the two scenario factories, NOT the Simulink model.
    % Re-instantiation by helper is separate: these objects are consumed here only.
    a44_geometry=zeros(300,9);
    a44_err=zeros(1,7);
    a44_count=0;
    while true
        a44_count=a44_count+1;
        assert(a44_count<=size(a44_geometry,1),'Unexpected scenario duration.');
        a44_bE=a44_base.Actors(a44_egoIndex);a44_bT=a44_base.Actors(a44_targetIndex);
        a44_vE=a44_variant.Actors(a44_egoIndex);a44_vT=a44_variant.Actors(a44_targetIndex);
        a44_sampleErr=[norm(a44_vT.Position-a44_bT.Position-[a44_delta 0 0],inf), ...
            norm(a44_vE.Position-a44_bE.Position,inf), ...
            norm(a44_vT.Velocity-a44_bT.Velocity,inf), ...
            norm(a44_vE.Velocity-a44_bE.Velocity,inf), ...
            abs(a44_vT.Yaw-a44_bT.Yaw),abs(a44_vE.Yaw-a44_bE.Yaw), ...
            abs(a44_variant.SimulationTime-a44_base.SimulationTime)];
        assert(all(isfinite(a44_sampleErr)),'Nonfinite geometry difference.');
        a44_err=max(a44_err,a44_sampleErr);
        assert(all(a44_sampleErr<=a44_tol),'Offset-only geometry invariant failed.');
        a44_geometry(a44_count,:)=[a44_base.SimulationTime,a44_bE.Position(1), ...
            a44_vE.Position(1),a44_bT.Position(1),a44_vT.Position(1), ...
            norm(a44_bE.Velocity),norm(a44_vE.Velocity),norm(a44_bT.Velocity),norm(a44_vT.Velocity)];
        a44_ok1=advance(a44_base);
        a44_ok2=advance(a44_variant);
        assert(a44_ok1==a44_ok2,'Scenario factories terminate at different samples.');
        if ~a44_ok1, break; end
    end
    assert(a44_count>1,'Insufficient geometry samples.');
    a44_geometry=a44_geometry(1:a44_count,:);
    a44_geomTable=array2table(a44_geometry,'VariableNames',{'TimeSeconds','BaseEgoX','VariantEgoX', ...
        'BaseTargetX','VariantTargetX','BaseEgoSpeed','VariantEgoSpeed','BaseTargetSpeed','VariantTargetSpeed'});
    writetable(a44_geomTable,fullfile(a44_run,'scenario_geometry.csv'));
    a44_g=struct('schema_version',a44_version,'matlab_release',string(version('-release')), ...
        'base_function',a44_baseName,'variant_function',a44_variantName,'delta_m',a44_delta, ...
        'base_reference_dx_m',a44_baseDx,'variant_reference_dx_m',a44_variantDx, ...
        'target_initial_shift_m',a44_initialShift,'scenario_stop_time_s',a44_base.StopTime, ...
        'sample_time_s',a44_base.SampleTime,'geometry_samples',a44_count, ...
        'last_geometry_time_s',a44_geometry(end,1), ...
        'max_target_offset_error_m',a44_err(1),'max_ego_position_difference_m',a44_err(2), ...
        'max_target_velocity_difference_mps',a44_err(3),'max_ego_velocity_difference_mps',a44_err(4), ...
        'max_target_yaw_difference_deg',a44_err(5),'max_ego_yaw_difference_deg',a44_err(6), ...
        'max_time_difference_s',a44_err(7),'geometry_pass',true,'sim_called',false);
    a44_write_text(fullfile(a44_run,'geometry_result.json'),jsonencode(a44_g,'PrettyPrint',true));
    fprintf('A44_GEOMETRY_PASS samples=%d base_dx=%.3f variant_dx=%.3f\n', ...
        a44_count,a44_baseDx,a44_variantDx);

    % The official helper only allows its predefined scenario names.
    % Temporarily bind the existing allowed Scenario 06 name to our fixed
    % adapter through the current batch session's path. This is not a
    % modification of the official helper, scenario source or MATLAB path file.
    % The adapter calls the exact variant independently checked above,
    % asserts its returned geometry, and emits its own distinct marker.
    % Any marker during load_system is recorded separately and does not
    % count as proof of the subsequent explicit helper call.
    clear a44_base a44_variant a44_bActors a44_vActors a44_baseEgo a44_variantEgo a44_bE a44_bT a44_vE a44_vT a44_ba a44_va
    clear scenario_06_AEB_CCRb_6_initialGap_12m
    addpath(a44_bindingDir,'-begin');
    rehash;
    assert(strcmpi(which(char(a44_baseName)),a44_binding), ...
        'Session adapter is not first in function resolution. No setup attempted.');
    a44_loadTrace=evalc('load_system(''AEBTestBench'');');
    a44_write_text(fullfile(a44_run,'load_trace.txt'),a44_loadTrace);
    fprintf('%s\n',a44_loadTrace);
    assert(strcmpi(which('helperSLAEBSetup'),a44_helper),'Official helper path changed.');
    a44_bindingBefore=which(char(a44_baseName));
    assert(strcmpi(a44_bindingBefore,a44_binding),'Adapter path changed during load.');
    assert(strcmpi(which(char(a44_variantName)),a44_generated),'Variant path changed during load.');
    a44_trace=evalc('helperSLAEBSetup(scenarioFcnName=a44_baseName);');
    a44_write_text(fullfile(a44_run,'helper_trace.txt'),a44_trace);
    fprintf('%s\n',a44_trace);
    a44_bindingAfter=which(char(a44_baseName));
    a44_variantMarker=sprintf('A44_VARIANT_FACTORY_CALLED delta_m=%d',a44_delta);
    a44_bindingPattern=sprintf('(?m)^A44_BINDING_FACTORY_RETURNED delta_m=%d ref_dx_m=([0-9.]+)\\s*$',a44_delta);
    a44_returnTokens=regexp(a44_trace,a44_bindingPattern,'tokens');
    a44_returnOK=~isempty(a44_returnTokens);
    for a44_i=1:numel(a44_returnTokens)
        a44_observedDx=str2double(a44_returnTokens{a44_i}{1});
        assert(isfinite(a44_observedDx) && abs(a44_observedDx-(16.7+a44_delta))<=a44_tol, ...
            'Adapter returned incorrect initial reference distance.');
    end
    a44_s=struct('schema_version',a44_version,'matlab_release',string(version('-release')), ...
        'variant_function',a44_variantName,'binding_function',a44_baseName,'delta_m',a44_delta, ...
        'variant_path_verified',strcmpi(which(char(a44_variantName)),a44_generated), ...
        'binding_path_verified',strcmpi(a44_bindingBefore,a44_binding)&&strcmpi(a44_bindingAfter,a44_binding), ...
        'binding_path_before_helper',string(a44_bindingBefore),'binding_path_after_helper',string(a44_bindingAfter), ...
        'setup_used_variant_factory',contains(a44_trace,a44_variantMarker)&&a44_returnOK, ...
        'setup_binding_return_count',numel(a44_returnTokens), ...
        'solver',string(get_param('AEBTestBench','Solver')), ...
        'stop_time_setting',string(get_param('AEBTestBench','StopTime')), ...
        'simulation_mode',string(get_param('AEBTestBench','SimulationMode')), ...
        'sim_called',false);
    assert(strcmpi(get_param('AEBTestBench','FileName'),a44_model),'Wrong loaded model.');
    assert(a44_s.variant_path_verified && a44_s.binding_path_verified,'Variant or binding path changed during setup.');
    assert(a44_s.solver=="ode45" && a44_s.stop_time_setting=="inf" && a44_s.simulation_mode=="normal", ...
        'Model settings differ from baseline.');
    % During an actual closed-loop experiment, retain the checked adapter
    % throughout initialization and execution. The pre-sim receipt is
    % written first; setup_result.json is emitted only after restoration.
    if a44_full
        assert(a44_s.setup_used_variant_factory,'Explicit setup did not return the expected variant.');
        a44_write_text(fullfile(a44_run,'setup_before_sim.json'),jsonencode(a44_s,'PrettyPrint',true));
        assert(~isfile(fullfile(a44_run,'scenario06_raw.mat')),'Refusing to overwrite raw simulation.');
        assert(~isfolder(fullfile(a44_run,'scenario06')),'Refusing to overwrite exported data.');
        % Save the provenance that is absent from the legacy schema's scenario name.
        scenarioName=a44_baseName;
        scenarioVariantName=a44_variantName;
        targetLongitudinalOffsetMeters=a44_delta;
        modelFile=get_param('AEBTestBench','FileName');
        solverName=get_param('AEBTestBench','Solver');
        stopTimeSetting=get_param('AEBTestBench','StopTime');
        simulationMode=get_param('AEBTestBench','SimulationMode');
        simIn=Simulink.SimulationInput('AEBTestBench');
        simIn=simIn.setModelParameter('ReturnWorkspaceOutputs','on');
        fprintf('A44_SIMULATE delta_m=%d\n',a44_delta);
        a44_timer=tic;
        simOut=sim(simIn);
        elapsedSeconds=toc(a44_timer);
        % Persist the raw MAT immediately before path checks/extraction.
        a44_raw=fullfile(a44_run,'scenario06_raw.mat');
        save(a44_raw,'simOut','scenarioName','scenarioVariantName','targetLongitudinalOffsetMeters', ...
            'elapsedSeconds','modelFile','solverName','stopTimeSetting','simulationMode','-v7.3');
        fprintf('A44_RAW_SAVED delta_m=%d seconds=%.6f\n',a44_delta,elapsedSeconds);
        a44_actualPath=which(char(a44_baseName));
        a44_actualVariant=which(char(a44_variantName));
        assert(strcmpi(a44_actualPath,a44_binding)&&strcmpi(a44_actualVariant,a44_generated), ...
            'Adapter or derivative path changed during simulation.');
        assert(strcmpi(get_param('AEBTestBench','FileName'),a44_model),'Model changed during simulation.');
        assert(strcmpi(get_param('AEBTestBench','Solver'),solverName) && ...
            strcmpi(get_param('AEBTestBench','StopTime'),stopTimeSetting) && ...
            strcmpi(get_param('AEBTestBench','SimulationMode'),simulationMode),'Model settings changed during simulation.');
        addpath(fileparts(mfilename('fullpath')),'-begin');
        a44_result=a4_export_run(a44_raw,a44_run,"06");
        a44_simReceipt=struct('schema_version',"a44-closed-loop-v1",'status',"COMPLETED", ...
            'delta_m',a44_delta,'base_function',a44_baseName,'variant_function',a44_variantName, ...
            'binding_path_after_sim',string(a44_actualPath),'variant_path_after_sim',string(a44_actualVariant), ...
            'setup_confirmed',true,'sim_called',true,'sim_wall_seconds',elapsedSeconds, ...
            'csv_verified_count',a44_result.csv_verified_count,'stop_event',a44_result.stop_event);
        a44_write_text(fullfile(a44_run,'closed_loop_receipt.json'),jsonencode(a44_simReceipt,'PrettyPrint',true));
    end
    % Remove session-only dispatch mapping and restore
    % the official function resolution. The setup receipt describes the setup phase;
    % the separate closed_loop_receipt.json describes actual sim() execution.
    rmpath(a44_bindingDir);
    clear scenario_06_AEB_CCRb_6_initialGap_12m
    rehash;
    a44_s.official_path_restored=strcmpi(which(char(a44_baseName)),a44_orig);
    assert(a44_s.official_path_restored,'Official scenario resolution not restored.');
    a44_write_text(fullfile(a44_run,'setup_result.json'),jsonencode(a44_s,'PrettyPrint',true));
    fprintf('A44_SETUP_INSPECTED return_count=%d marker_observed=%d full_simulation=%d\n', ...
        a44_s.setup_binding_return_count,a44_s.setup_used_variant_factory,a44_full);
catch a44_ME
    fprintf(2,'A44_INSPECTION_ERROR\n%s\n',getReport(a44_ME,'extended','hyperlinks','off'));
    rethrow(a44_ME)
end

function a44_write_text(path,content)
fid=fopen(path,'w','n','UTF-8');
assert(fid~=-1,'Cannot write preflight evidence.');
cleanup=onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid,'%s\n',char(content));
end
