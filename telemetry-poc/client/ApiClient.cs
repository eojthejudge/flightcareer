using System;
using System.IO;
using System.Net.Http;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Threading.Tasks;

namespace FlightCareer.TelemetryPoc
{
    internal static class ApiClient
    {
        public static async Task<CreateFlightSessionResponse> CreateSessionAsync(
            HttpClient client,
            string pilotId,
            TelemetrySample sample)
        {
            var request = new CreateFlightSessionRequest
            {
                PilotId = pilotId,
                InitialTelemetry = sample
            };
            using (HttpResponseMessage response = await PostJsonAsync(client, "flight-sessions", request))
            {
                CreateFlightSessionResponse result =
                    await ReadJsonAsync<CreateFlightSessionResponse>(response);
                return result;
            }
        }

        public static async Task SendTelemetryAsync(
            HttpClient client,
            string sessionId,
            TelemetrySample sample)
        {
            using (HttpResponseMessage response = await PostJsonAsync(
                client,
                "flight-sessions/" + Uri.EscapeDataString(sessionId) + "/telemetry",
                sample))
            {
                response.EnsureSuccessStatusCode();
            }
        }

        private static async Task<HttpResponseMessage> PostJsonAsync<T>(
            HttpClient client,
            string path,
            T value)
        {
            string json = Serialize(value);
            using (var content = new StringContent(json, Encoding.UTF8, "application/json"))
            {
                HttpResponseMessage response = await client.PostAsync(path, content);
                response.EnsureSuccessStatusCode();
                return response;
            }
        }

        private static async Task<T> ReadJsonAsync<T>(HttpResponseMessage response)
        {
            string json = await response.Content.ReadAsStringAsync();
            var serializer = new DataContractJsonSerializer(typeof(T));
            using (var stream = new MemoryStream(Encoding.UTF8.GetBytes(json)))
            {
                return (T)serializer.ReadObject(stream);
            }
        }

        private static string Serialize<T>(T value)
        {
            var serializer = new DataContractJsonSerializer(typeof(T));
            using (var stream = new MemoryStream())
            {
                serializer.WriteObject(stream, value);
                return Encoding.UTF8.GetString(stream.ToArray());
            }
        }
    }

    [DataContract]
    internal sealed class CreateFlightSessionRequest
    {
        [DataMember(Name = "pilot_id", Order = 1)]
        public string PilotId { get; set; }

        [DataMember(Name = "initial_telemetry", Order = 2)]
        public TelemetrySample InitialTelemetry { get; set; }
    }

    [DataContract]
    internal sealed class CreateFlightSessionResponse
    {
        [DataMember(Name = "session_id", Order = 1)]
        public string SessionId { get; set; }
    }

    [DataContract]
    internal sealed class TelemetrySample
    {
        [DataMember(Name = "timestamp", Order = 1)]
        public string Timestamp { get; set; }

        [DataMember(Name = "aircraft_title", Order = 2)]
        public string AircraftTitle { get; set; }

        [DataMember(Name = "latitude", Order = 3)]
        public double Latitude { get; set; }

        [DataMember(Name = "longitude", Order = 4)]
        public double Longitude { get; set; }

        [DataMember(Name = "altitude_feet", Order = 5)]
        public double AltitudeFeet { get; set; }

        [DataMember(Name = "groundspeed_knots", Order = 6)]
        public double GroundspeedKnots { get; set; }

        [DataMember(Name = "fuel_percent", Order = 7)]
        public double FuelPercent { get; set; }

        [DataMember(Name = "engine_running", Order = 8)]
        public bool EngineRunning { get; set; }

        [DataMember(Name = "on_ground", Order = 9)]
        public bool OnGround { get; set; }
    }
}
