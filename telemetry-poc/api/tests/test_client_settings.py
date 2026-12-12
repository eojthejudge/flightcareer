import os
from pathlib import Path
import subprocess

import pytest


@pytest.mark.skipif(os.name != "nt", reason="Windows DPAPI and .NET Framework are required")
def test_client_settings_are_protected_and_removable(tmp_path: Path) -> None:
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe"
    if not compiler.is_file():
        pytest.skip(".NET Framework compiler is not installed")

    client_settings = Path(__file__).resolve().parents[2] / "client" / "ClientSettings.cs"
    harness = tmp_path / "SettingsTest.cs"
    harness.write_text(
        r"""
using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using FlightCareer.TelemetryPoc;

internal static class SettingsTest
{
    private static void Check(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }

    private static void Main(string[] args)
    {
        string path = Path.Combine(args[0], "settings", "settings.dat");
        var store = new ClientSettingsStore(path);
        Check(store.Load() == null, "Missing settings should return null");
        store.Delete();
        store.Save(new ClientSettings {
            ApiUrl = "https://example.test/", Username = "pilot-name", Password = "secret-password"
        });
        byte[] file = File.ReadAllBytes(path);
        string bytes = Encoding.UTF8.GetString(file);
        Check(!bytes.Contains("secret-password") && !bytes.Contains("pilot-name"),
            "Settings must not contain plaintext credentials");
        var loaded = store.Load();
        Check(loaded.ApiUrl == "https://example.test/" && loaded.Username == "pilot-name"
            && loaded.Password == "secret-password", "Settings round trip failed");

        store.Save(new ClientSettings {
            ApiUrl = "http://localhost:8000/", Username = "new-pilot", Password = "new-password"
        });
        loaded = store.Load();
        Check(loaded.Username == "new-pilot" && loaded.Password == "new-password"
            && loaded.ApiUrl == "http://localhost:8000/", "Settings replacement failed");
        File.WriteAllBytes(path, ProtectedData.Protect(
            Encoding.UTF8.GetBytes("{}"), null, DataProtectionScope.CurrentUser));
        try {
            store.Load();
            throw new Exception("Incomplete settings must not be silently accepted");
        } catch (InvalidDataException) { }
        File.WriteAllBytes(path, new byte[] { 1, 2, 3 });
        try {
            store.Load();
            throw new Exception("Corrupt settings must not be silently accepted");
        } catch (CryptographicException) { }
        store.Delete();
        Check(store.Load() == null, "Delete failed");
        store.Delete();
    }
}
""",
        encoding="utf-8",
    )
    executable = tmp_path / "SettingsTest.exe"
    subprocess.run(
        [
            str(compiler),
            "/nologo",
            f"/out:{executable}",
            "/reference:System.Runtime.Serialization.dll",
            "/reference:System.Security.dll",
            str(client_settings),
            str(harness),
        ],
        check=True,
    )
    subprocess.run([str(executable), str(tmp_path)], check=True)
