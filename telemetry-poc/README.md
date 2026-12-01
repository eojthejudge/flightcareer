# MSFS telemetry integration PoC

This proof of concept checks the SimConnect-to-local-API path before the career backend is built. It reads aircraft title, position, altitude, groundspeed, total fuel percentage (derived from total quantity and capacity), first-engine combustion state, and on-ground state once per second. It creates an in-memory flight session at the local API and posts subsequent telemetry samples.

## SDK choice

The client uses Microsoft's managed `Microsoft.FlightSimulator.SimConnect` assembly from the MSFS SDK rather than a third-party wrapper. Microsoft's [managed-client guide](https://docs.flightsimulator.com/msfs2024/flighting/programming-apis/simconnect/programming-simconnect-clients-using-managed-code/) documents that wrapper for .NET Framework 4.7 or later, requires a Windows message pump for `ReceiveMessage`, and describes how to register data structures. The PoC therefore targets .NET Framework 4.8 and copies the managed assembly and native `SimConnect.dll` from the local SDK into the build output; no SDK binaries are committed.

## Run the API

From `telemetry-poc` in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\api\requirements-dev.txt
python -m uvicorn main:app --app-dir .\api --host 127.0.0.1 --port 8000
```

The API is deliberately bound to loopback and stores sessions in memory. It is a development receiver only; it has no authentication or persistence and must not be exposed to a network.

Run the API tests from `telemetry-poc\api` with `python -m pytest`.

## Build and run the Windows client

1. Install the MSFS 2024 SDK from the simulator's Developer Mode.
2. Set `MSFS_SDK_PATH` to the SDK root directory containing `SimConnect SDK\lib\managed\Microsoft.FlightSimulator.SimConnect.dll`.
3. Start MSFS 2024 and the API above on the same PC.
4. In another PowerShell window, from `telemetry-poc\client`, build and run:

```powershell
$env:MSFS_SDK_PATH = 'C:\MSFS SDK'
$env:FLIGHTCAREER_API_URL = 'http://127.0.0.1:8000/'
$env:FLIGHTCAREER_PILOT_ID = 'poc-pilot'
dotnet build .\FlightCareer.TelemetryPoc.csproj
.\bin\Debug\net48\FlightCareer.TelemetryPoc.exe
```

Replace `C:\MSFS SDK` with the actual SDK installation path. The client retries the SimConnect connection every three seconds, displays the latest sample, and logs API/connection errors to the console. Closing and reopening the simulator should produce a fresh API flight session.

## Verify the API without MSFS

With the API running, use the built-in interactive API docs at `http://127.0.0.1:8000/docs`. `GET /health` checks readiness; `POST /flight-sessions` and `POST /flight-sessions/{session_id}/telemetry` exercise the same payload contract as the client.

The simulator connection/reconnect acceptance still requires a Windows machine with MSFS 2024 and its SDK installed.
