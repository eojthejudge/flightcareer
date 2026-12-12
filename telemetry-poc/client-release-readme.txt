FlightCareer telemetry client

Requirements

- Windows with .NET Framework 4.8.
- Microsoft Flight Simulator 2020 or 2024, and the MSFS 2020 SDK version
  specified in SDK-VERSION.txt. Compatibility with other SDK versions and
  simulator/client combinations has not been fully verified.
- A FlightCareer account, an accepted assignment, and a flight session.
- A reachable FlightCareer API. Remote connections require HTTPS.

Setup

This package does not include Microsoft's SimConnect DLLs. Install the matching
MSFS 2020 SDK from the simulator's Developer Mode SDK installer. Copy both files
from your SDK installation into the directory containing the client executable:

  SimConnect SDK\lib\managed\Microsoft.FlightSimulator.SimConnect.dll
  SimConnect SDK\lib\SimConnect.dll

Run FlightCareer.TelemetryPoc.exe. Enter the FlightCareer API URL, username,
and password, then select Sign in. Choose a created or in-progress flight from
the list; use Refresh if a newly created session is not listed. Start the
simulator if it is not already running. For a new flight, the client displays
preflight failures and retries until the flight conditions match. The client
version appears in the window title; see CHANGELOG.md for release notes.

Select "Remember API URL and credentials" to save them after successful sign-in,
encrypted for your Windows account in
%LOCALAPPDATA%\FlightCareer\Telemetry\settings.dat. Other programs running as
that account can access them. Uncheck "Remember API URL and credentials" to
remove them and stop saving them. The flight session ID is not saved.

Configure passenger and cargo payload station mappings for the actual aircraft
in the dashboard before connecting. Station layouts can differ between aircraft
variants and simulator versions. If mappings change after connecting, restart
the client.

The telemetry client currently supports one flight session per launch. Do not
use this development setup as a tamper-proof system.
