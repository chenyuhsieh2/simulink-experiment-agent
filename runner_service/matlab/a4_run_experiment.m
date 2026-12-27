% A4_RUN_EXPERIMENT v1.0.0. Batch entry script, run in MATLAB base workspace.
% Fixed allowlist only. No arbitrary MATLAB command, model, or parameter
% passed from a prompt. Do not save/modify the source SLX or scenario files.
% Environment is set by run_preflight.py, not by the LLM.
try
    a4_runnerDir=fileparts(mfilename('fullpath'));
    a4_root=getenv('A4_EXAMPLE_ROOT');
    a4_runDir=getenv('A4_RUN_DIR');
    a4_id=string(getenv('A4_SCENARIO_ID'));
    assert(strcmp(version('-release'),'2024b'),'MATLAB R2024b is required for this preflight.');
    assert(any(a4_id==["06","07"]),'Unsupported scenario identifier.');
    assert(isfolder(a4_root) && isfolder(a4_runDir),'Missing example root or run directory.');
    assert(~isfile(fullfile(a4_runDir,'simulation_result.json')), ...
        'Refusing to overwrite a completed run.');
    assert(~isfolder(fullfile(a4_runDir,char("scenario"+a4_id))), ...
        'Refusing to overwrite existing analysis.');
    a4_raw=fullfile(a4_runDir,char("scenario"+a4_id+"_raw.mat"));
    assert(~isfile(a4_raw),'Refusing to overwrite raw evidence.');

    if a4_id=="06"
        scenarioName="scenario_06_AEB_CCRb_6_initialGap_12m";
    else
        scenarioName="scenario_07_AEB_CCRb_6_initialGap_40m";
    end

    a4_projectRoot=fullfile(a4_root,'AutonomousEmergencyBraking');
    a4_scenarioDir=fullfile(a4_root,'AEBTestScenarios','AutonomousEmergencyBraking');
    a4_model=fullfile(a4_projectRoot,'TestBench','AEBTestBench.slx');
    a4_helper=fullfile(a4_projectRoot,'TestBench','helperSLAEBSetup.m');
    a4_scenario=fullfile(a4_scenarioDir,char(scenarioName+".m"));
    assert(isfile(a4_model) && isfile(a4_helper) && isfile(a4_scenario), ...
        'The official example dependencies were not found.');

    fprintf('A4_START scenario %s\n',char(scenarioName));
    a4_project=openProject(a4_projectRoot); %#ok<NASGU>
    addpath(a4_scenarioDir,'-begin');
    addpath(a4_runnerDir,'-begin');
    assert(strcmpi(which('AEBTestBench.slx'),a4_model),'Unexpected model on MATLAB path.');
    assert(strcmpi(which('helperSLAEBSetup'),a4_helper),'Unexpected helper on MATLAB path.');
    assert(strcmpi(which(char(scenarioName)),a4_scenario),'Unexpected scenario on MATLAB path.');

    % Script rather than a function: run helper in the batch base workspace,
    % matching the verified manual invocation and avoiding GUI-only open_system.
    load_system('AEBTestBench');
    helperSLAEBSetup(scenarioFcnName=scenarioName);
    modelFile=get_param('AEBTestBench','FileName');
    solverName=get_param('AEBTestBench','Solver');
    stopTimeSetting=get_param('AEBTestBench','StopTime');
    simulationMode=get_param('AEBTestBench','SimulationMode');
    assert(strcmpi(modelFile,a4_model),'Unexpected loaded model file.');
    assert(strcmpi(solverName,'ode45') && strcmpi(stopTimeSetting,'inf') && ...
        strcmpi(simulationMode,'normal'),'Model settings differ from manual baseline.');
    fprintf('A4_SIMULATE solver=%s stop=%s mode=%s\n', ...
        solverName,stopTimeSetting,simulationMode);

    simIn=Simulink.SimulationInput('AEBTestBench');
    simIn=simIn.setModelParameter('ReturnWorkspaceOutputs','on');
    a4_timer=tic;
    simOut=sim(simIn);
    elapsedSeconds=toc(a4_timer);

    % Persist raw data immediately, before any extraction or diagnostics.
    save(a4_raw,'simOut','scenarioName','elapsedSeconds','modelFile', ...
        'solverName','stopTimeSetting','simulationMode','-v7.3');
    fprintf('A4_RAW_SAVED %.6f seconds\n',elapsedSeconds);
    disp(simOut.SimulationMetadata.ExecutionInfo);
    a4_result=a4_export_run(a4_raw,a4_runDir,a4_id); %#ok<NASGU>
    fprintf('A4_MATLAB_SUCCESS scenario %s\n',char(a4_id));
catch a4_ME
    fprintf(2,'A4_MATLAB_ERROR\n%s\n',getReport(a4_ME,'extended','hyperlinks','off'));
    rethrow(a4_ME)
end
