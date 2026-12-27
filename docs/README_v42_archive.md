# Assignment 4 — v4.2 integration candidate

## Scope

This is a provisional integration candidate and does not change the previously tested v4.1 image or its `agent.py` and `tools.py`. The new entry point delegates legacy requests to that same module. Simulation requests use a deliberately bounded natural-language grammar, LLM function-tool selection, exact tool-call authorization, and a separate typed confirmation. No arbitrary path, shell, MATLAB code, model name, or model parameter is accepted through the simulation API. Ambiguous, negated, mixed, unsupported or multi-scenario requests are not executed. This version supports one real Scenario 06 or 07 job at a time, not the whole A1 requirements list.

The Agent runs in a Podman image derived from the already-tested v4.1 image. A thin authenticated HTTP bridge invokes the previously locally verified batch Runner in the licensed Windows MATLAB R2024b environment. The same bridge/runner interface can run with an appropriately licensed Linux MATLAB container if required and verified. Host bridge and MATLAB are **outside Podman in this provisional configuration**; no instructor approval of the deployment boundary is asserted. HTTP with a random bearer token on a private local WSL adapter is intended for single-user demonstration, not production security. No wildcard/public bind, remote access, production TLS, multi-user authentication, or persistent job registry is provided.

The bridge preserves the real preflight output, including logs, MAT, signal CSV, and artifact manifest. It returns validated, allowlisted evidence, not LLM-generated numeric claims. The LLM must emit one matching function call, and the user must confirm RUN 06 or RUN 07; an unsuccessful or ambiguous LLM decision never starts a simulation. On connection loss or polling timeout the status is unknown; check the job before resubmitting. Jobs are idempotent by request ID only during the life of one bridge process. Do not force-stop the service or launch a duplicate when a job may be active.

## Build

Extract this ZIP in a separate directory. Do not overwrite the A4 repository or measured evidence. First start the existing Podman machine if needed, and ensure `localhost/simulink-experiment-agent:a4-v41` exists. Build a new tag:

```powershell
$candidate = Join-Path $env:USERPROFILE "Downloads\assignment4-v42-integration"
podman build --pull=never -f "$candidate\Containerfile.a42" -t simulink-experiment-agent:a4-v42 "$candidate"
```

## Bridge (PowerShell A)

Find the private Windows WSL adapter IPv4 address (the same Windows host used by the prior LM Studio Podman test; verify rather than assuming it):

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Where-Object {$_.InterfaceAlias -like '*WSL*'} | Select-Object InterfaceAlias,IPAddress
```

Set `$hostIp` to that verified address. Do not bind a public interface, and do not disable the firewall. If the address cannot be established, stop and inspect. Start a second PowerShell process before starting the blocking server so it inherits token and URL without displaying the token.

```powershell
$env:A4_RUNNER_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(32))").Trim()
$env:A4_RUNNER_URL = "http://${hostIp}:8765"
$env:LM_STUDIO_BASE_URL = "http://${hostIp}:1234/v1"
Start-Process powershell.exe -ArgumentList '-NoExit'
$example = Join-Path $env:USERPROFILE "Documents\MATLAB\Examples\R2024b\autonomous_control\AEBWithSensorFusionExample"
$output = Join-Path $env:USERPROFILE "aeb-assignment4-runs\runner_agent"
python "$candidate\runner_service\runner_api.py" --bind "$hostIp" --example-root "$example" --output-root "$output" --matlab "C:\Program Files\MATLAB\R2024b\bin\matlab.exe" --timeout 600
```

## Bridge connectivity (PowerShell B, inherited environment)

```powershell
if (-not $env:A4_RUNNER_TOKEN) { throw "Missing inherited token" }
Invoke-RestMethod "$env:A4_RUNNER_URL/health" -Headers @{Authorization="Bearer $env:A4_RUNNER_TOKEN"}
podman run --rm --pull=never -e "A4_RUNNER_URL=$env:A4_RUNNER_URL" -e "A4_RUNNER_TOKEN=$env:A4_RUNNER_TOKEN" --entrypoint python localhost/simulink-experiment-agent:a4-v42 -c "from simulation_client import RunnerClient; print(RunnerClient().health())"
```

A healthy response means the configured API is reachable; it does not test MATLAB or the LLM. If connectivity fails, preserve output. Do not expose this service to the internet or disable firewall protections. Do not print/share the bearer token.

## Real Agent test (only after health succeeds)

Enable the previously used LM Studio server and load the same `google/gemma-4-e4b` model. From the Git repository directory, retain the existing read-only models mount for the legacy branch:

```powershell
podman run --rm -it --pull=never -e "A4_RUNNER_URL=$env:A4_RUNNER_URL" -e "A4_RUNNER_TOKEN=$env:A4_RUNNER_TOKEN" -e "LM_STUDIO_BASE_URL=$env:LM_STUDIO_BASE_URL" -v "${PWD}/models:/app/models:ro" localhost/simulink-experiment-agent:a4-v42
```

Example permitted input: `請執行 Scenario 07 模擬並回報結果`. Enter exactly `RUN 07` only after the authorized plan/tool decision is shown. The server allows one active job. The completed evidence directory is under `aeb-assignment4-runs/runner_agent`. Keep bridge running until job completes; inspect status if a communication failure occurs rather than retrying. After completion stop idle bridge with Ctrl+C; remove environment variables/close the two shells. No raw MATLAB command is passed from the LLM.

## Tests and limitations

The new tests exercise bounded grammar, LLM-tool authorization, lack of confirmation, evidence validation, real loopback HTTP with fake execution, auth, schema, job idempotency and busy behavior. Synthetic fixtures are not experimental evidence. No Windows WSL, Podman, LM Studio or MATLAB was executed in the build environment. The candidate requires real integration verification and separately recorded results. The earlier v4.1 evaluation remains historical; no new benchmark result is claimed. Prior verified manual/runner runs should not be overwritten.

References: https://docs.podman.io/en/latest/markdown/podman-run.1.html ; https://www.mathworks.com/help/matlab/ref/matlabwindows.html
