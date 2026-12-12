using System;
using System.IO;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Security.Cryptography;

namespace FlightCareer.TelemetryPoc
{
    [DataContract]
    internal sealed class ClientSettings
    {
        [DataMember]
        public string ApiUrl { get; set; }

        [DataMember]
        public string Username { get; set; }

        [DataMember]
        public string Password { get; set; }
    }

    internal sealed class ClientSettingsStore
    {
        private readonly string _path;

        public ClientSettingsStore(string path)
        {
            _path = path;
        }

        public static ClientSettingsStore ForCurrentUser()
        {
            return new ClientSettingsStore(Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "FlightCareer",
                "Telemetry",
                "settings.dat"));
        }

        public ClientSettings Load()
        {
            byte[] encrypted;
            try
            {
                encrypted = File.ReadAllBytes(_path);
            }
            catch (FileNotFoundException)
            {
                return null;
            }
            catch (DirectoryNotFoundException)
            {
                return null;
            }
            byte[] json = ProtectedData.Unprotect(encrypted, null, DataProtectionScope.CurrentUser);
            using (var stream = new MemoryStream(json))
            {
                var serializer = new DataContractJsonSerializer(typeof(ClientSettings));
                var settings = (ClientSettings)serializer.ReadObject(stream);
                if (settings == null || string.IsNullOrWhiteSpace(settings.ApiUrl)
                    || string.IsNullOrWhiteSpace(settings.Username)
                    || string.IsNullOrEmpty(settings.Password))
                {
                    throw new InvalidDataException("Saved settings are incomplete.");
                }
                return settings;
            }
        }

        public void Save(ClientSettings settings)
        {
            byte[] json;
            using (var stream = new MemoryStream())
            {
                new DataContractJsonSerializer(typeof(ClientSettings)).WriteObject(stream, settings);
                json = stream.ToArray();
            }
            byte[] encrypted = ProtectedData.Protect(json, null, DataProtectionScope.CurrentUser);
            Directory.CreateDirectory(Path.GetDirectoryName(_path));
            string temporaryPath = _path + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                File.WriteAllBytes(temporaryPath, encrypted);
                if (File.Exists(_path))
                {
                    File.Replace(temporaryPath, _path, null);
                }
                else
                {
                    File.Move(temporaryPath, _path);
                }
            }
            finally
            {
                if (File.Exists(temporaryPath))
                {
                    File.Delete(temporaryPath);
                }
            }
        }

        public void Delete()
        {
            try
            {
                File.Delete(_path);
            }
            catch (DirectoryNotFoundException)
            {
            }
        }
    }
}
