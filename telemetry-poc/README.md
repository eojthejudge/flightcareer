# MSFS SimConnect telemetry client

The Windows client reads aircraft title, position, altitude, groundspeed, fuel, engine state, and on-ground state from Microsoft Flight Simulator once per second. It signs in to FlightCareer and uploads telemetry to an existing flight session; it does not create assignments or sessions. One MSFS 2020 flight has worked, but broader compatibility remains experimental.

## Building from source

- Windows with .NET Framework 4.8 and the .NET SDK for building.
- MSFS 2020 or MSFS 2024 running, with Developer Mode enabled.
- The SDK for the simulator being used installed locally.
- The FlightCareer Compose stack running on the same PC, or a reachable HTTPS deployment.
- An accepted assignment with a flight session created from the dashboard.

The client uses Microsoft's managed `Microsoft.FlightSimulator.SimConnect` assembly. Microsoft's [managed-client guide](https://docs.flightsimulator.com/msfs2024/flighting/programming-apis/simconnect/programming-simconnect-clients-using-managed-code/) documents this wrapper for .NET Framework 4.7 or later and requires a Windows message pump for `ReceiveMessage`. The project targets .NET Framework 4.8 and copies the managed assembly and native `SimConnect.dll` from the SDK selected through `MSFS_SDK_PATH` into the build output; no SDK binaries are committed. A successful build against an SDK does not establish runtime compatibility with another simulator version. Other SDK/client combinations and reconnect behavior still need verification.

## Start a career flight

1. Start the FlightCareer stack from the repository root with `docker compose up --wait`.
2. Sign in to the dashboard, accept an assignment, and choose **Start flight session**.
3. Keep the simulator running, then open PowerShell and build and run the client:

```powershell
cd telemetry-poc\client
$env:MSFS_SDK_PATH = 'I:\MSFS 2024 SDK'
$env:FLIGHTCAREER_API_URL = 'http://127.0.0.1:8000/'
dotnet build .\FlightCareer.TelemetryPoc.csproj
.\bin\Debug\net48\FlightCareer.TelemetryPoc.exe
```

Replace the repository path or SDK path if yours differs; set `MSFS_SDK_PATH` to the root of the SDK for the simulator you intend to run. In the client window, enter the same FlightCareer username and password used by the dashboard and select **Sign in**. Choose a created or in-progress flight session from the list to begin monitoring; select **Refresh** if a newly created session is not listed. The client retries the SimConnect connection every three seconds if the simulator is not available yet. For a new flight it displays preflight failures and retries with each new sample until the flight conditions match.

The client sends one authenticated telemetry sample per second to the selected session. The first sample starts the flight only if its timestamp is within 30 seconds, the simulator reports the reserved aircraft's registration (ATC ID), the aircraft is on the ground, and its position is within 3 nautical miles of the departure airport. The client fetches the aircraft's passenger-seat and cargo-hold station mappings from FlightCareer and reports those SimConnect station weights with each sample. Passenger missions require the configured number of occupied passenger stations; cargo missions require the offer's cargo weight within 1 kg. Configure the 1-based station indexes in the dashboard while the aircraft is available or reserved, before the flight starts; passenger stations should exclude the pilot and crew. Station layouts can differ between aircraft variants and simulator versions: in one MSFS 2020 Cessna 172 flight, the mappings needed adjustment and the tested aircraft had one cargo slot. If you change a mapping after the client connects, restart the client so it fetches the updated mapping. A failed preflight sample is not stored; the client waits for the next sample and retries. Once accepted, the session moves to `in_progress`, the dashboard shows sample progress, and flight submission becomes available. The access token stays in memory; the client reauthenticates if it expires. Remote API URLs must use HTTPS; HTTP is accepted only for loopback development.

Select **Remember API URL and credentials** to save them after a successful sign-in. They are stored in `%LOCALAPPDATA%\FlightCareer\Telemetry\settings.dat`, encrypted using Windows data protection for the current Windows account. Other programs running as that account can access the saved credentials. Uncheck the option to remove them and stop saving them. The flight session ID is never saved. An explicitly set `FLIGHTCAREER_API_URL` takes precedence over the saved URL; credentials are filled only when the URLs match.

The current telemetry checks are preliminary: the API trusts client-supplied observations and does not verify the simulator aircraft identity. Do not treat telemetry as tamper-proof or use this development setup for competitive or adversarial play.

## Portable distribution

Build a ZIP using the MSFS 2020 SDK and an output filename stem:

```powershell
.\telemetry-poc\package-client.ps1 -SdkPath 'I:\MSFS SDK' -OutputPath 'C:\path\to\FlightCareer-Telemetry.zip'
```

The output directory must already exist. The script appends the client version to the filename (for example, `FlightCareer-Telemetry-0.1.0.zip`) and refuses to overwrite an existing ZIP. Set the client version in `client\FlightCareer.TelemetryPoc.csproj` and add a matching heading to `CHANGELOG.md` for each release. The client version appears in the window title and is independent of the telemetry protocol version and the SDK version.

The package contains the client, setup instructions, release notes, and the SDK version used to build it; it does not contain Microsoft SDK DLLs. Redistribution permission for those DLLs has not been established. Recipients need .NET Framework 4.8 and their own matching MSFS 2020 SDK installation, but do not need the .NET SDK or source code. The included `README.txt` explains which two SimConnect DLLs to copy next to the executable and how to connect to FlightCareer. Compatibility of the distributed build with both simulator versions still needs testing.

## Development-only legacy receiver

`api/` contains the original unauthenticated in-memory receiver used during the initial integration proof. The career client no longer uses it; use the FlightCareer Compose API described above.
