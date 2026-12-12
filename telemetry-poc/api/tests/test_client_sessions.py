import os
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(os.name != "nt", reason=".NET Framework is required")
def test_client_lists_only_active_flight_sessions(tmp_path: Path) -> None:
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe"
    if not compiler.is_file():
        pytest.skip(".NET Framework compiler is not installed")

    api_client = Path(__file__).resolve().parents[2] / "client" / "ApiClient.cs"
    harness = tmp_path / "SessionsTest.cs"
    harness.write_text(
        r"""
using System;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using FlightCareer.TelemetryPoc;

internal sealed class FakeHandler : HttpMessageHandler
{
    public string Body;
    public HttpStatusCode Status = HttpStatusCode.OK;

    protected override Task<HttpResponseMessage> SendAsync(
        HttpRequestMessage request, CancellationToken cancellationToken)
    {
        if (request.Method != HttpMethod.Get
            || request.RequestUri.AbsolutePath != "/assignments"
            || request.Headers.Authorization == null
            || request.Headers.Authorization.Scheme != "Bearer"
            || request.Headers.Authorization.Parameter != "token")
            throw new Exception("Invalid assignment request");
        return Task.FromResult(new HttpResponseMessage(Status) {
            Content = new StringContent(Body)
        });
    }
}

internal static class SessionsTest
{
    private static void Check(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }

    private static void Main()
    {
        var handler = new FakeHandler();
        var client = new HttpClient(handler) { BaseAddress = new Uri("https://example.test/") };
        handler.Body = @"[
          {""flight_session_id"":null,""flight_status"":null},
          {""flight_session_id"":""11111111-1111-1111-1111-111111111111"",
           ""flight_status"":""created"",""mission_reference"":""M1"",
           ""departure_airport"":""LSZB"",""arrival_airport"":""LSZA"",
           ""aircraft_registration"":""HB-ABC""},
          {""flight_session_id"":""22222222-2222-2222-2222-222222222222"",
           ""flight_status"":""in_progress"",""mission_reference"":""M2"",
           ""departure_airport"":""LSZA"",""arrival_airport"":""LSZB"",
           ""aircraft_registration"":""HB-DEF""},
          {""flight_status"":""submitted""},
          {""flight_status"":""accepted""},
          {""flight_status"":""rejected""}
        ]";
        var sessions = ApiClient.GetActiveFlightSessionsAsync(client, "token").GetAwaiter().GetResult();
        Check(sessions.Length == 2, "Only created and in-progress flights should be listed");
        Check(sessions[0].FlightSessionId.StartsWith("1111")
            && sessions[0].ToString().Contains("M1")
            && sessions[0].ToString().Contains("LSZB")
            && sessions[0].ToString().Contains("HB-ABC")
            && sessions[0].ToString().Contains("Not started"), "Created flight display is incomplete");
        Check(sessions[1].FlightSessionId.StartsWith("2222")
            && sessions[1].ToString().Contains("In progress"), "In-progress flight not shown");

        handler.Body = "[]";
        Check(ApiClient.GetActiveFlightSessionsAsync(client, "token")
            .GetAwaiter().GetResult().Length == 0, "Empty list should be supported");
        handler.Body = "[{\"flight_status\":\"created\",\"flight_session_id\":\"invalid\"}]";
        try {
            ApiClient.GetActiveFlightSessionsAsync(client, "token").GetAwaiter().GetResult();
            throw new Exception("Invalid active sessions must be rejected");
        } catch (InvalidDataException) { }
        handler.Body = "null";
        try {
            ApiClient.GetActiveFlightSessionsAsync(client, "token").GetAwaiter().GetResult();
            throw new Exception("Null responses must be rejected");
        } catch (InvalidDataException) { }
        handler.Status = HttpStatusCode.Unauthorized;
        handler.Body = "{}";
        try {
            ApiClient.GetActiveFlightSessionsAsync(client, "token").GetAwaiter().GetResult();
            throw new Exception("Authentication errors must be reported");
        } catch (ApiRequestException exception) {
            Check(exception.StatusCode == HttpStatusCode.Unauthorized, "Wrong status");
        }
    }
}
""",
        encoding="utf-8",
    )
    executable = tmp_path / "SessionsTest.exe"
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            f"/out:{executable}",
            "/reference:System.Net.Http.dll",
            "/reference:System.Runtime.Serialization.dll",
            str(api_client),
            str(harness),
        ],
        check=True,
    )
    subprocess.run([str(executable)], check=True)


@pytest.mark.skipif(os.name != "nt", reason="Windows Forms and the MSFS SDK are required")
def test_client_session_selection_and_preflight_retry(tmp_path: Path) -> None:
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe"
    client_dir = Path(__file__).resolve().parents[2] / "client"
    sdk = os.environ.get("MSFS_SDK_PATH")
    if (
        not compiler.is_file()
        or shutil.which("dotnet") is None
        or not sdk
        or not (Path(sdk) / "SimConnect SDK" / "lib" / "managed" / "Microsoft.FlightSimulator.SimConnect.dll").is_file()
        or not (client_dir / "obj" / "project.assets.json").is_file()
    ):
        pytest.skip("A restored client project and MSFS SDK are required")

    build_dir = tmp_path / "client"
    subprocess.run(
        [
            "dotnet", "build", str(client_dir / "FlightCareer.TelemetryPoc.csproj"),
            "--no-restore", "--output", str(build_dir),
        ],
        check=True,
    )
    harness = tmp_path / "WindowTest.cs"
    harness.write_text(
        r"""
using System;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

internal sealed class FakeHandler : HttpMessageHandler
{
    public int Logins;
    public int Uploads;
    public bool ExpireNextList;
    public bool EmptyList;
    protected override Task<HttpResponseMessage> SendAsync(
        HttpRequestMessage request, CancellationToken cancellationToken)
    {
        string path = request.RequestUri.AbsolutePath;
        HttpStatusCode status = HttpStatusCode.OK;
        string body;
        if (path == "/auth/login") {
            Logins++;
            body = "{\"access_token\":\"token\"}";
        } else if (path == "/assignments") {
            if (ExpireNextList) {
                ExpireNextList = false;
                status = HttpStatusCode.Unauthorized;
                body = "{}";
            } else {
                body = EmptyList ? "[]" : "[{\"flight_session_id\":\"11111111-1111-1111-1111-111111111111\","
                    + "\"flight_status\":\"created\",\"mission_reference\":\"M1\","
                    + "\"departure_airport\":\"LSZB\",\"arrival_airport\":\"LSZA\","
                    + "\"aircraft_registration\":\"HB-ABC\"}]";
            }
        } else if (path.EndsWith("/preflight-config")) {
            body = "{\"flight_session_id\":\"22222222-2222-2222-2222-222222222222\"}";
        } else if (path.EndsWith("/telemetry")) {
            Uploads++;
            status = Uploads == 1 ? HttpStatusCode.Conflict : HttpStatusCode.OK;
            body = Uploads == 1
                ? "{\"detail\":\"Preflight check failed: Aircraft must be on the ground to start\"}"
                : "{}";
        } else {
            throw new Exception("Unexpected request: " + path);
        }
        return Task.FromResult(new HttpResponseMessage(status) { Content = new StringContent(body) });
    }
}

internal static class WindowTest
{
    private const BindingFlags Flags = BindingFlags.Instance | BindingFlags.NonPublic;
    private static void Check(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }
    private static T Field<T>(object target, string name)
    {
        return (T)target.GetType().GetField(name, Flags).GetValue(target);
    }
    private static void CallAsync(object target, string method, params object[] args)
    {
        Task task = (Task)target.GetType().GetMethod(method, Flags).Invoke(target, args);
        DateTime deadline = DateTime.UtcNow.AddSeconds(10);
        while (!task.IsCompleted && DateTime.UtcNow < deadline) {
            Application.DoEvents();
            Thread.Sleep(1);
        }
        Check(task.IsCompleted, method + " did not complete");
        task.GetAwaiter().GetResult();
    }

    [STAThread]
    private static void Main(string[] args)
    {
        Assembly assembly = Assembly.LoadFrom(args[0]);
        Type storeType = assembly.GetType("FlightCareer.TelemetryPoc.ClientSettingsStore", true);
        object store = Activator.CreateInstance(storeType, new object[] { Path.Combine(args[1], "settings.dat") });
        Type windowType = assembly.GetType("FlightCareer.TelemetryPoc.TelemetryWindow", true);
        var handler = new FakeHandler();
        var client = new HttpClient(handler) { BaseAddress = new Uri("https://example.test/") };
        var window = (Form)Activator.CreateInstance(windowType,
            BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic,
            null, new object[] { client, store }, null);
        try {
            Field<TextBox>(window, "_username").Text = "pilot";
            Field<TextBox>(window, "_password").Text = "password";
            CallAsync(window, "SignInAsync");
            var sessions = Field<ComboBox>(window, "_flightSessions");
            Check(handler.Logins == 1 && sessions.Items.Count == 1 && sessions.SelectedIndex == -1,
                "Sign-in should list sessions without selecting one");
            handler.EmptyList = true;
            CallAsync(window, "RefreshSessionsAsync");
            Check(sessions.Items.Count == 0 && !sessions.Enabled
                && Field<Label>(window, "_status").Text.Contains("No active flight sessions"),
                "Empty lists should tell the pilot to create and refresh a session");
            handler.EmptyList = false;
            handler.ExpireNextList = true;
            CallAsync(window, "RefreshSessionsAsync");
            Check(handler.Logins == 2 && sessions.Items.Count == 1, "Expired list token should reauthenticate");
            sessions.SelectedIndex = 0;
            sessions.GetType().GetMethod("OnSelectionChangeCommitted", Flags)
                .Invoke(sessions, new object[] { EventArgs.Empty });
            DateTime deadline = DateTime.UtcNow.AddSeconds(10);
            while (!Field<Label>(window, "_status").Text.Contains("different flight session")
                && DateTime.UtcNow < deadline) {
                Application.DoEvents();
                Thread.Sleep(1);
            }
            Check(Field<Label>(window, "_status").Text.Contains("different flight session"),
                "Selecting a session should request and validate its preflight configuration");
            Check(Field<Button>(window, "_startButton").Enabled && sessions.Enabled,
                "The pilot must be able to retry after configuration failure");

            windowType.GetField("_activeFlightSessionId", Flags)
                .SetValue(window, "11111111-1111-1111-1111-111111111111");
            object sample = Activator.CreateInstance(
                assembly.GetType("FlightCareer.TelemetryPoc.TelemetrySample", true));
            CallAsync(window, "SendTelemetryAsync", sample, 0);
            Check(Field<Label>(window, "_status").Text.Contains("Waiting for flight conditions"),
                "Preflight rejection should report waiting");
            Check(!Field<bool>(window, "_telemetryUploadsPaused"), "Preflight failure must not pause uploads");
            CallAsync(window, "SendTelemetryAsync", sample, 0);
            Check(handler.Uploads == 2 && Field<Label>(window, "_status").Text.Contains("Telemetry accepted"),
                "The next telemetry sample should retry and be accepted");
        } finally {
            window.Dispose();
            client.Dispose();
        }
    }
}
""",
        encoding="utf-8",
    )
    executable = tmp_path / "WindowTest.exe"
    subprocess.run(
        [
            str(compiler), "/nologo", f"/out:{executable}",
            "/reference:System.Net.Http.dll", "/reference:System.Windows.Forms.dll",
            str(harness),
        ],
        check=True,
    )
    subprocess.run(
        [str(executable), str(build_dir / "FlightCareer.TelemetryPoc.exe"), str(tmp_path)],
        check=True,
        timeout=30,
    )
