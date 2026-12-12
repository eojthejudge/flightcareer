using System;
using System.IO;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Threading.Tasks;

namespace FlightCareer.TelemetryPoc
{
    internal static class ApiClient
    {
        public static async Task<string> LoginAsync(
            HttpClient client,
            string username,
            string password)
        {
            var request = new LoginRequest { Username = username, Password = password };
            using (HttpResponseMessage response = await PostJsonAsync(client, "auth/login", request))
            {
                await EnsureSuccessAsync(response);
                LoginResponse result = await ReadJsonAsync<LoginResponse>(response);
                if (result == null || string.IsNullOrWhiteSpace(result.AccessToken))
                {
                    throw new InvalidDataException("The API returned an empty access token.");
                }

                return result.AccessToken;
            }
        }

        public static async Task<FlightPreflightConfig> GetFlightPreflightConfigAsync(
            HttpClient client,
            string accessToken,
            string flightSessionId)
        {
            using (var request = new HttpRequestMessage(
                HttpMethod.Get,
                "flight-sessions/" + Uri.EscapeDataString(flightSessionId)
                    + "/preflight-config"))
            {
                request.Headers.Authorization = new AuthenticationHeaderValue(
                    "Bearer",
                    accessToken);
                using (HttpResponseMessage response = await client.SendAsync(request))
                {
                    await EnsureSuccessAsync(response);
                    return await ReadJsonAsync<FlightPreflightConfig>(response);
                }
            }
        }

        public static async Task<FlightSessionOption[]> GetActiveFlightSessionsAsync(
            HttpClient client,
            string accessToken)
        {
            using (var request = new HttpRequestMessage(HttpMethod.Get, "assignments"))
            {
                request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
                using (HttpResponseMessage response = await client.SendAsync(request))
                {
                    await EnsureSuccessAsync(response);
                    FlightSessionOption[] assignments = await ReadJsonAsync<FlightSessionOption[]>(response);
                    if (assignments == null)
                    {
                        throw new InvalidDataException("The API returned an empty assignments response.");
                    }

                    var active = new List<FlightSessionOption>();
                    foreach (FlightSessionOption assignment in assignments)
                    {
                        if (assignment == null)
                        {
                            throw new InvalidDataException("The API returned an invalid assignment.");
                        }
                        if (assignment.FlightStatus == null && assignment.FlightSessionId == null)
                        {
                            continue;
                        }
                        if (assignment.FlightStatus == "submitted"
                            || assignment.FlightStatus == "accepted"
                            || assignment.FlightStatus == "rejected")
                        {
                            continue;
                        }
                        Guid flightId;
                        if ((assignment.FlightStatus != "created"
                                && assignment.FlightStatus != "in_progress")
                            || !Guid.TryParse(assignment.FlightSessionId, out flightId)
                            || flightId == Guid.Empty
                            || string.IsNullOrWhiteSpace(assignment.MissionReference)
                            || string.IsNullOrWhiteSpace(assignment.DepartureAirport)
                            || string.IsNullOrWhiteSpace(assignment.ArrivalAirport)
                            || string.IsNullOrWhiteSpace(assignment.AircraftRegistration))
                        {
                            throw new InvalidDataException("The API returned an invalid flight session.");
                        }
                        active.Add(assignment);
                    }
                    return active.ToArray();
                }
            }
        }

        public static async Task SendTelemetryAsync(
            HttpClient client,
            string accessToken,
            string flightSessionId,
            TelemetrySample sample)
        {
            var batch = new TelemetryBatch
            {
                Version = 1,
                Samples = new[] { sample }
            };
            string json = Serialize(batch);
            using (var request = new HttpRequestMessage(
                HttpMethod.Post,
                "flight-sessions/" + Uri.EscapeDataString(flightSessionId) + "/telemetry"))
            {
                request.Headers.Authorization = new AuthenticationHeaderValue(
                    "Bearer",
                    accessToken);
                request.Content = new StringContent(json, Encoding.UTF8, "application/json");
                using (HttpResponseMessage response = await client.SendAsync(request))
                {
                    await EnsureSuccessAsync(response);
                }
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
                return await client.PostAsync(path, content);
            }
        }

        private static async Task EnsureSuccessAsync(HttpResponseMessage response)
        {
            if (response.IsSuccessStatusCode)
            {
                return;
            }

            string details = await response.Content.ReadAsStringAsync();
            throw new ApiRequestException(
                response.StatusCode,
                string.Format(
                    "API returned HTTP {0} ({1}): {2}",
                    (int)response.StatusCode,
                    response.ReasonPhrase,
                    details));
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
    internal sealed class LoginRequest
    {
        [DataMember(Name = "username", Order = 1)]
        public string Username { get; set; }

        [DataMember(Name = "password", Order = 2)]
        public string Password { get; set; }
    }

    [DataContract]
    internal sealed class LoginResponse
    {
        [DataMember(Name = "access_token", Order = 1)]
        public string AccessToken { get; set; }
    }

    [DataContract]
    internal sealed class FlightSessionOption
    {
        [DataMember(Name = "flight_session_id")]
        public string FlightSessionId { get; set; }

        [DataMember(Name = "flight_status")]
        public string FlightStatus { get; set; }

        [DataMember(Name = "mission_reference")]
        public string MissionReference { get; set; }

        [DataMember(Name = "departure_airport")]
        public string DepartureAirport { get; set; }

        [DataMember(Name = "arrival_airport")]
        public string ArrivalAirport { get; set; }

        [DataMember(Name = "aircraft_registration")]
        public string AircraftRegistration { get; set; }

        public override string ToString()
        {
            return string.Format("{0} | {1} - {2} | {3} | {4}",
                MissionReference, DepartureAirport, ArrivalAirport, AircraftRegistration,
                FlightStatus == "created" ? "Not started" : "In progress");
        }
    }

    [DataContract]
    internal sealed class TelemetryBatch
    {
        [DataMember(Name = "version", Order = 1)]
        public int Version { get; set; }

        [DataMember(Name = "samples", Order = 2)]
        public TelemetrySample[] Samples { get; set; }
    }

    [DataContract]
    internal sealed class FlightPreflightConfig
    {
        [DataMember(Name = "flight_session_id", Order = 1)]
        public string FlightSessionId { get; set; }

        [DataMember(Name = "aircraft_registration", Order = 2)]
        public string AircraftRegistration { get; set; }

        [DataMember(Name = "passenger_station_indexes", Order = 3)]
        public int[] PassengerStationIndexes { get; set; }

        [DataMember(Name = "cargo_station_indexes", Order = 4)]
        public int[] CargoStationIndexes { get; set; }

        [DataMember(Name = "mission_kind", Order = 5)]
        public string MissionKind { get; set; }

        [DataMember(Name = "cargo_kg", Order = 6)]
        public string CargoKg { get; set; }
    }

    [DataContract]
    internal sealed class PayloadStationReading
    {
        [DataMember(Name = "station_index", Order = 1)]
        public int StationIndex { get; set; }

        [DataMember(Name = "weight_kg", Order = 2)]
        public double WeightKg { get; set; }
    }

    internal sealed class ApiRequestException : Exception
    {
        public ApiRequestException(HttpStatusCode statusCode, string message)
            : base(message)
        {
            StatusCode = statusCode;
        }

        public HttpStatusCode StatusCode { get; private set; }
    }

    [DataContract]
    internal sealed class TelemetrySample
    {
        [DataMember(Name = "timestamp", Order = 1)]
        public string Timestamp { get; set; }

        [DataMember(Name = "aircraft_title", Order = 2)]
        public string AircraftTitle { get; set; }

        [DataMember(Name = "aircraft_registration", Order = 3)]
        public string AircraftRegistration { get; set; }

        [DataMember(Name = "payload_stations", Order = 4)]
        public PayloadStationReading[] PayloadStations { get; set; }

        [DataMember(Name = "latitude", Order = 5)]
        public double Latitude { get; set; }

        [DataMember(Name = "longitude", Order = 6)]
        public double Longitude { get; set; }

        [DataMember(Name = "altitude_feet", Order = 7)]
        public double AltitudeFeet { get; set; }

        [DataMember(Name = "groundspeed_knots", Order = 8)]
        public double GroundspeedKnots { get; set; }

        [DataMember(Name = "fuel_percent", Order = 9)]
        public double FuelPercent { get; set; }

        [DataMember(Name = "engine_running", Order = 10)]
        public bool EngineRunning { get; set; }

        [DataMember(Name = "on_ground", Order = 11)]
        public bool OnGround { get; set; }
    }
}
