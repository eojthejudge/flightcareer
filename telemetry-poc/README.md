# MSFS SimConnect telemetry client

The Windows client reads aircraft title, position, altitude, groundspeed, fuel, engine state, and on-ground state from MSFS 2024 once per second. It signs in to FlightCareer and uploads telemetry to an existing flight session; it does not create assignments or sessions.

## Requirements

- Windows with .NET Framework 4.8 and the .NET SDK.
- MSFS 2024 running, with Developer Mode enabled.
- The MSFS 2024 SDK installed locally.
- The FlightCareer Compose stack running on the same PC, or a reachable HTTPS deployment.
- An accepted assignment with a flight session created from the dashboard.

The client uses Microsoft's managed `Microsoft.FlightSimulator.SimConnect` assembly. Microsoft's [managed-client guide](https://docs.flightsimulator.com/msfs2024/flighting/programming-apis/simconnect/programming-simconnect-clients-using-managed-code/) documents this wrapper for .NET Framework 4.7 or later and requires a Windows message pump for `ReceiveMessage`. The project targets .NET Framework 4.8 and copies the managed assembly and native `SimConnect.dll` from the local SDK into the build output; no SDK binaries are committed.

## Start a career flight

1. Start the FlightCareer stack from the repository root with `docker compose up --wait`.
2. Sign in to the dashboard, accept an assignment, and choose **Start flight session**. Copy the session UUID shown on the assignment.
3. Keep MSFS 2024 running, then open PowerShell and build and run the client:

```powershell
cd telemetry-poc\client
$env:MSFS_SDK_PATH = 'I:\MSFS 2024 SDK'
$env:FLIGHTCAREER_API_URL = 'http://127.0.0.1:8000/'
dotnet build .\FlightCareer.TelemetryPoc.csproj
.\bin\Debug\net48\FlightCareer.TelemetryPoc.exe
```

Replace the repository path or SDK path if yours differs. In the client window, enter the same FlightCareer username and password used by the dashboard, paste the flight session UUID, and click **Connect and start**. The client retries the SimConnect connection every three seconds if MSFS is not available yet.

The client sends one authenticated telemetry sample per second to the selected session. The first accepted sample moves the session to `in_progress`; the dashboard then shows sample progress and enables flight submission. The client keeps the access token and password in process memory only, and reauthenticates if the short-lived token expires. It does not write credentials to disk. Remote API URLs must use HTTPS; HTTP is accepted only for loopback development.

The current telemetry checks are preliminary: the API trusts client-supplied observations and does not verify the simulator aircraft identity. Do not treat telemetry as tamper-proof or use this development setup for competitive or adversarial play.

## Development-only legacy receiver

`api/` contains the original unauthenticated in-memory receiver used during the initial integration proof. The career client no longer uses it; use the FlightCareer Compose API described above.
