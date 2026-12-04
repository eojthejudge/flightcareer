using System;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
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
        private readonly TextBox _apiUrl = new TextBox();
        private readonly TextBox _username = new TextBox();
        private readonly TextBox _password = new TextBox();
        private readonly TextBox _flightSessionId = new TextBox();
        private readonly Label _status = new Label();
        private readonly Button _startButton = new Button();
        private readonly System.Windows.Forms.Timer _reconnectTimer;
        private string _accessToken;
        private string _accountUsername;
        private string _accountPassword;
        private string _activeFlightSessionId;
        private int _uploadInProgress;
        private int _connectionGeneration;
        private bool _telemetryUploadsPaused;
        private SimConnect _simConnect;

        public TelemetryWindow(HttpClient httpClient)
        {
            _httpClient = httpClient;
            Text = "FlightCareer Telemetry";
            ClientSize = new System.Drawing.Size(560, 270);
            MinimumSize = new System.Drawing.Size(560, 310);
            StartPosition = FormStartPosition.CenterScreen;

            var fields = new TableLayoutPanel
            {
                ColumnCount = 2,
                RowCount = 4,
                Left = 12,
                Top = 12,
                Width = 520,
                Height = 156
            };
            fields.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 145));
            fields.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            for (int row = 0; row < fields.RowCount; row++)
            {
                fields.RowStyles.Add(new RowStyle(SizeType.Absolute, 38));
            }

            _apiUrl.Text = httpClient.BaseAddress.AbsoluteUri;
            _password.UseSystemPasswordChar = true;
            AddInput(fields, 0, "API URL", _apiUrl);
            AddInput(fields, 1, "Username", _username);
            AddInput(fields, 2, "Password", _password);
            AddInput(fields, 3, "Flight session ID", _flightSessionId);

            _startButton.Text = "Connect and start";
            _startButton.Left = 12;
            _startButton.Top = 178;
            _startButton.Width = 150;
            _startButton.Click += async (sender, args) => await StartMonitoringAsync();

            _status.AutoSize = true;
            _status.Left = 12;
            _status.Top = 220;
            _status.Text = "Enter your account and the session ID from the dashboard.";

            Controls.Add(fields);
            Controls.Add(_startButton);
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

        private static void AddInput(
            TableLayoutPanel layout,
            int row,
            string labelText,
            TextBox input)
        {
            var label = new Label
            {
                AutoSize = true,
                Anchor = AnchorStyles.Left,
                Text = labelText
            };
            input.Dock = DockStyle.Fill;
            layout.Controls.Add(label, 0, row);
            layout.Controls.Add(input, 1, row);
        }

        private async Task StartMonitoringAsync()
        {
            string apiUrl = _apiUrl.Text.Trim();
            if (!Uri.TryCreate(apiUrl, UriKind.Absolute, out Uri parsedApiUrl)
                || (parsedApiUrl.Scheme != Uri.UriSchemeHttp
                    && parsedApiUrl.Scheme != Uri.UriSchemeHttps))
            {
                SetStatus("Enter a valid HTTP(S) API URL.");
                return;
            }

            if (parsedApiUrl.Scheme != Uri.UriSchemeHttps && !parsedApiUrl.IsLoopback)
            {
                SetStatus("Use HTTPS for remote API URLs; HTTP is allowed only on loopback.");
                return;
            }

            if (!Guid.TryParse(_flightSessionId.Text.Trim(), out Guid flightSessionId))
            {
                SetStatus("Enter the flight session ID shown on the dashboard.");
                return;
            }

            _accountUsername = _username.Text.Trim();
            _accountPassword = _password.Text;
            if (string.IsNullOrWhiteSpace(_accountUsername) || _accountPassword.Length == 0)
            {
                SetStatus("Enter your FlightCareer username and password.");
                return;
            }

            _httpClient.BaseAddress = new Uri(apiUrl.TrimEnd('/') + "/");
            _activeFlightSessionId = flightSessionId.ToString("D");
            _startButton.Enabled = false;
            _status.Text = "Signing in to FlightCareer...";

            try
            {
                _accessToken = await ApiClient.LoginAsync(
                    _httpClient,
                    _accountUsername,
                    _accountPassword);
                _apiUrl.Enabled = false;
                _username.Enabled = false;
                _password.Enabled = false;
                _flightSessionId.Enabled = false;
                _reconnectTimer.Start();
                SetStatus("Signed in. Connecting to MSFS 2024...");
                TryConnect();
            }
            catch (ApiRequestException exception)
            {
                _startButton.Enabled = true;
                SetStatus("Sign-in failed: " + exception.Message);
                Log("FlightCareer sign-in failed: " + exception.Message);
            }
            catch (HttpRequestException exception)
            {
                _startButton.Enabled = true;
                SetStatus("Could not reach the FlightCareer API: " + exception.Message);
                Log("FlightCareer API connection failed: " + exception.Message);
            }
            catch (TaskCanceledException exception)
            {
                _startButton.Enabled = true;
                SetStatus("FlightCareer API request timed out: " + exception.Message);
                Log("FlightCareer API request timed out: " + exception.Message);
            }
            catch (SerializationException exception)
            {
                _startButton.Enabled = true;
                SetStatus("The API returned an invalid response: " + exception.Message);
                Log("Invalid FlightCareer API response: " + exception.Message);
            }
            catch (InvalidDataException exception)
            {
                _startButton.Enabled = true;
                SetStatus("The API returned an invalid response: " + exception.Message);
                Log("Invalid FlightCareer API response: " + exception.Message);
            }
        }

        private void TryConnect()
        {
            try
            {
                SimConnect client = new SimConnect(
                    "FlightCareer Telemetry",
                    Handle,
                    SimConnectMessage,
                    null,
                    0);
                _simConnect = client;
                _connectionGeneration++;
                client.OnRecvQuit += OnRecvQuit;
                client.OnRecvException += OnRecvException;
                client.OnRecvSimobjectData += OnRecvSimobjectData;
                RegisterAircraftData(client);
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

        private async void OnRecvSimobjectData(
            SimConnect sender,
            SIMCONNECT_RECV_SIMOBJECT_DATA data)
        {
            if (sender != _simConnect || (Requests)data.dwRequestID != Requests.Aircraft)
            {
                return;
            }

            AircraftData aircraft = (AircraftData)data.dwData[0];
            var sample = new TelemetrySample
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

            if (!_telemetryUploadsPaused)
            {
                SetStatus(string.Format(
                    CultureInfo.InvariantCulture,
                    "{0} | {1:F5}, {2:F5} | {3:F0} ft | {4:F1} kt",
                    sample.AircraftTitle,
                    sample.Latitude,
                    sample.Longitude,
                    sample.AltitudeFeet,
                    sample.GroundspeedKnots));
            }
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
            await SendTelemetryAsync(sample, _connectionGeneration);
        }

        private async Task SendTelemetryAsync(TelemetrySample sample, int connectionGeneration)
        {
            if (_accessToken == null || _telemetryUploadsPaused)
            {
                return;
            }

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

                try
                {
                    await ApiClient.SendTelemetryAsync(
                        _httpClient,
                        _accessToken,
                        _activeFlightSessionId,
                        sample);
                }
                catch (ApiRequestException exception)
                    when (exception.StatusCode == HttpStatusCode.Unauthorized)
                {
                    _accessToken = await ApiClient.LoginAsync(
                        _httpClient,
                        _accountUsername,
                        _accountPassword);
                    await ApiClient.SendTelemetryAsync(
                        _httpClient,
                        _accessToken,
                        _activeFlightSessionId,
                        sample);
                    Log("Reauthenticated with FlightCareer after access-token expiry.");
                }
            }
            catch (ApiRequestException exception)
            {
                _telemetryUploadsPaused = true;
                SetStatus("Telemetry upload paused: " + exception.Message);
                Log("FlightCareer rejected telemetry; uploads paused: " + exception.Message);
            }
            catch (HttpRequestException exception)
            {
                Log("Telemetry upload failed; the next sample will retry: " + exception.Message);
            }
            catch (TaskCanceledException exception)
            {
                Log("Telemetry upload timed out; the next sample will retry: " + exception.Message);
            }
            catch (SerializationException exception)
            {
                _telemetryUploadsPaused = true;
                SetStatus("Telemetry upload paused: invalid API response.");
                Log("Invalid response during telemetry upload; uploads paused: " + exception.Message);
            }
            catch (InvalidDataException exception)
            {
                _telemetryUploadsPaused = true;
                SetStatus("Telemetry upload paused: invalid API response.");
                Log("Invalid response during telemetry upload; uploads paused: " + exception.Message);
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
