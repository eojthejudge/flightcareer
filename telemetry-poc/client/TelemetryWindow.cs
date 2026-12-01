using System;
using System.Globalization;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.FlightSimulator.SimConnect;

namespace FlightCareer.TelemetryPoc
{
    internal sealed class TelemetryWindow : Form
    {
        private const int SimConnectMessage = 0x0402;
        private const int ReconnectIntervalMilliseconds = 3000;

        private readonly HttpClient _httpClient;
        private readonly string _pilotId;
        private readonly Label _status;
        private readonly System.Windows.Forms.Timer _reconnectTimer;
        private SimConnect _simConnect;
        private string _sessionId;
        private int _uploadInProgress;
        private int _connectionGeneration;

        public TelemetryWindow(HttpClient httpClient, string pilotId)
        {
            _httpClient = httpClient;
            _pilotId = pilotId;
            Text = "FlightCareer Telemetry PoC";
            Width = 480;
            Height = 100;
            StartPosition = FormStartPosition.CenterScreen;

            _status = new Label
            {
                AutoSize = true,
                Left = 12,
                Top = 18,
                Text = "Waiting for MSFS 2024..."
            };
            Controls.Add(_status);

            _reconnectTimer = new System.Windows.Forms.Timer
            {
                Interval = ReconnectIntervalMilliseconds
            };
            _reconnectTimer.Tick += (sender, args) =>
            {
                if (_simConnect == null)
                {
                    TryConnect();
                }
            };
            Load += (sender, args) =>
            {
                _reconnectTimer.Start();
                TryConnect();
            };
        }

        protected override void WndProc(ref Message message)
        {
            if (message.Msg == SimConnectMessage && _simConnect != null)
            {
                _simConnect.ReceiveMessage();
            }
            else
            {
                base.WndProc(ref message);
            }
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            _reconnectTimer.Stop();
            Disconnect();
            base.OnFormClosed(e);
        }

        private void TryConnect()
        {
            try
            {
                SimConnect client = new SimConnect(
                    "FlightCareer Telemetry PoC",
                    Handle,
                    SimConnectMessage,
                    null,
                    0);
                client.OnRecvQuit += OnRecvQuit;
                client.OnRecvException += OnRecvException;
                client.OnRecvSimobjectData += OnRecvSimobjectData;
                RegisterAircraftData(client);
                _simConnect = client;
                _connectionGeneration++;
                _sessionId = null;
                client.RequestDataOnSimObject(
                    Requests.Aircraft,
                    Definitions.Aircraft,
                    SimConnect.SIMCONNECT_OBJECT_ID_USER,
                    SIMCONNECT_PERIOD.SECOND,
                    SIMCONNECT_DATA_REQUEST_FLAG.DEFAULT,
                    0,
                    0,
                    0);
                SetStatus("Connected to SimConnect; waiting for telemetry...");
                Log("Connected to SimConnect.");
            }
            catch (COMException exception)
            {
                SetStatus("MSFS not available; retrying every 3 seconds.");
                Log("SimConnect connection failed: " + exception.Message);
                Disconnect();
            }
        }

        private static void RegisterAircraftData(SimConnect client)
        {
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "TITLE",
                null,
                SIMCONNECT_DATATYPE.STRING256,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "PLANE LATITUDE",
                "degrees",
                SIMCONNECT_DATATYPE.FLOAT64,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "PLANE LONGITUDE",
                "degrees",
                SIMCONNECT_DATATYPE.FLOAT64,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "PLANE ALTITUDE",
                "feet",
                SIMCONNECT_DATATYPE.FLOAT64,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "GROUND VELOCITY",
                "knots",
                SIMCONNECT_DATATYPE.FLOAT64,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "FUEL TOTAL QUANTITY",
                "gallons",
                SIMCONNECT_DATATYPE.FLOAT64,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "FUEL TOTAL CAPACITY",
                "gallons",
                SIMCONNECT_DATATYPE.FLOAT64,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "GENERAL ENG COMBUSTION:1",
                "bool",
                SIMCONNECT_DATATYPE.INT32,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.AddToDataDefinition(
                Definitions.Aircraft,
                "SIM ON GROUND",
                "bool",
                SIMCONNECT_DATATYPE.INT32,
                0,
                SimConnect.SIMCONNECT_UNUSED);
            client.RegisterDataDefineStruct<AircraftData>(Definitions.Aircraft);
        }

        private void OnRecvSimobjectData(SimConnect sender, SIMCONNECT_RECV_SIMOBJECT_DATA data)
        {
            if (sender != _simConnect || (Requests)data.dwRequestID != Requests.Aircraft)
            {
                return;
            }

            AircraftData aircraft = (AircraftData)data.dwData[0];
            TelemetrySample sample = new TelemetrySample
            {
                Timestamp = DateTime.UtcNow.ToString("O", CultureInfo.InvariantCulture),
                AircraftTitle = aircraft.Title,
                Latitude = aircraft.Latitude,
                Longitude = aircraft.Longitude,
                AltitudeFeet = aircraft.AltitudeFeet,
                GroundspeedKnots = aircraft.GroundspeedKnots,
                FuelPercent = aircraft.FuelCapacityGallons > 0
                    ? Math.Min(
                        100,
                        Math.Max(
                            0,
                            aircraft.FuelQuantityGallons / aircraft.FuelCapacityGallons * 100))
                    : 0,
                EngineRunning = aircraft.EngineCombustion != 0,
                OnGround = aircraft.OnGround != 0
            };

            SetStatus(string.Format(
                CultureInfo.InvariantCulture,
                "{0} | {1:F5}, {2:F5} | {3:F0} ft | {4:F1} kt",
                sample.AircraftTitle,
                sample.Latitude,
                sample.Longitude,
                sample.AltitudeFeet,
                sample.GroundspeedKnots));
            Log(string.Format(
                CultureInfo.InvariantCulture,
                "{0} | {1:F5}, {2:F5} | {3:F0} ft | {4:F1} kt | fuel {5:F1}% | engine {6} | on-ground {7}",
                sample.AircraftTitle,
                sample.Latitude,
                sample.Longitude,
                sample.AltitudeFeet,
                sample.GroundspeedKnots,
                sample.FuelPercent,
                sample.EngineRunning,
                sample.OnGround));
            _ = SendTelemetryAsync(sample, _connectionGeneration);
        }

        private async Task SendTelemetryAsync(TelemetrySample sample, int connectionGeneration)
        {
            if (Interlocked.Exchange(ref _uploadInProgress, 1) != 0)
            {
                Log("Skipping telemetry sample because an upload is still in progress.");
                return;
            }

            try
            {
                if (connectionGeneration != _connectionGeneration)
                {
                    return;
                }

                if (_sessionId == null)
                {
                    CreateFlightSessionResponse created = await ApiClient.CreateSessionAsync(
                        _httpClient,
                        _pilotId,
                        sample);
                    if (connectionGeneration != _connectionGeneration)
                    {
                        return;
                    }

                    _sessionId = created.SessionId;
                    Log("Started API flight session " + _sessionId + ".");
                }
                else
                {
                    await ApiClient.SendTelemetryAsync(_httpClient, _sessionId, sample);
                }
            }
            catch (HttpRequestException exception)
            {
                Log("Telemetry upload failed: " + exception.Message);
            }
            catch (TaskCanceledException exception)
            {
                Log("Telemetry upload timed out: " + exception.Message);
            }
            finally
            {
                Interlocked.Exchange(ref _uploadInProgress, 0);
            }
        }

        private void OnRecvQuit(SimConnect sender, SIMCONNECT_RECV data)
        {
            if (sender != _simConnect)
            {
                return;
            }

            Log("SimConnect reported simulator shutdown.");
            Disconnect();
            SetStatus("Simulator stopped; waiting to reconnect...");
        }

        private void OnRecvException(SimConnect sender, SIMCONNECT_RECV_EXCEPTION data)
        {
            if (sender == _simConnect)
            {
                Log(string.Format(
                    CultureInfo.InvariantCulture,
                    "SimConnect error {0} (send ID {1}, index {2}).",
                    data.dwException,
                    data.dwSendID,
                    data.dwIndex));
            }
        }

        private void Disconnect()
        {
            SimConnect client = _simConnect;
            _simConnect = null;
            _connectionGeneration++;
            _sessionId = null;
            if (client != null)
            {
                client.Dispose();
            }
        }

        private void SetStatus(string text)
        {
            if (IsDisposed)
            {
                return;
            }

            if (InvokeRequired)
            {
                BeginInvoke(new Action<string>(SetStatus), text);
                return;
            }

            _status.Text = text;
        }

        private static void Log(string message)
        {
            Console.WriteLine("[{0:O}] {1}", DateTime.UtcNow, message);
        }

        private enum Definitions
        {
            Aircraft = 0
        }

        private enum Requests
        {
            Aircraft = 0
        }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Ansi, Pack = 1)]
        private struct AircraftData
        {
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
            public string Title;
            public double Latitude;
            public double Longitude;
            public double AltitudeFeet;
            public double GroundspeedKnots;
            public double FuelQuantityGallons;
            public double FuelCapacityGallons;
            public int EngineCombustion;
            public int OnGround;
        }
    }
}
