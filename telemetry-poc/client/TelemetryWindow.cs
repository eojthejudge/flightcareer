using System;
using System.Globalization;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Security;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Xml;
using Microsoft.FlightSimulator.SimConnect;

namespace FlightCareer.TelemetryPoc
{
    internal sealed class TelemetryWindow : Form
    {
        private const int SimConnectMessage = 0x0402;
        private const int ReconnectIntervalMilliseconds = 3000;

        private HttpClient _httpClient;
        private readonly TextBox _apiUrl = new TextBox();
        private readonly TextBox _username = new TextBox();
        private readonly TextBox _password = new TextBox();
        private readonly ComboBox _flightSessions = new ComboBox();
        private readonly CheckBox _rememberCredentials = new CheckBox();
        private readonly ClientSettingsStore _settingsStore;
        private readonly Label _status = new Label();
        private readonly Button _startButton = new Button();
        private readonly Button _signInButton = new Button();
        private readonly Button _signOutButton = new Button();
        private readonly Button _refreshButton = new Button();
        private readonly System.Windows.Forms.Timer _reconnectTimer;
        private readonly Dictionary<uint, int> _payloadRequestStations =
            new Dictionary<uint, int>();
        private readonly Dictionary<int, PayloadStationCache> _payloadStationReadings =
            new Dictionary<int, PayloadStationCache>();
        private string _accessToken;
        private string _accountUsername;
        private string _accountPassword;
        private string _activeFlightSessionId;
        private int _uploadInProgress;
        private int _connectionGeneration;
        private bool _telemetryUploadsPaused;
        private FlightPreflightConfig _preflightConfig;
        private SimConnect _simConnect;
        private bool _usingSavedPassword;

        public TelemetryWindow(HttpClient httpClient)
            : this(httpClient, ClientSettingsStore.ForCurrentUser())
        {
        }

        internal TelemetryWindow(HttpClient httpClient, ClientSettingsStore settingsStore)
        {
            _httpClient = httpClient;
            _settingsStore = settingsStore;
            Text = "FlightCareer Telemetry v" + Application.ProductVersion;
            ClientSize = new System.Drawing.Size(560, 395);
            MinimumSize = new System.Drawing.Size(560, 435);
            StartPosition = FormStartPosition.CenterScreen;

            var fields = new TableLayoutPanel
            {
                ColumnCount = 2,
                RowCount = 3,
                Left = 12,
                Top = 12,
                Width = 520,
                Height = 118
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

            _rememberCredentials.Text = "Remember API URL and credentials on this Windows account";
            _rememberCredentials.AutoSize = true;
            _rememberCredentials.Left = 12;
            _rememberCredentials.Top = 136;
            LoadSettings();
            _apiUrl.TextChanged += (sender, args) => ClearSavedPassword();
            _username.TextChanged += (sender, args) => ClearSavedPassword();
            _password.TextChanged += (sender, args) => _usingSavedPassword = false;
            _rememberCredentials.CheckedChanged += (sender, args) =>
            {
                if (!_rememberCredentials.Checked)
                {
                    try
                    {
                        _settingsStore.Delete();
                    }
                    catch (Exception exception) when (IsSettingsException(exception))
                    {
                        _rememberCredentials.Checked = true;
                        ShowSettingsError("Could not forget saved credentials", exception);
                    }
                }
            };

            _signInButton.Text = "Sign in";
            _signInButton.SetBounds(12, 168, 110, 30);
            _signInButton.Click += async (sender, args) => await SignInAsync();
            _signOutButton.Text = "Sign out";
            _signOutButton.SetBounds(130, 168, 110, 30);
            _signOutButton.Enabled = false;
            _signOutButton.Click += (sender, args) => SignOut();

            var sessionLabel = new Label
            {
                Text = "Active flight session",
                AutoSize = true,
                Left = 12,
                Top = 213
            };
            _flightSessions.SetBounds(12, 235, 410, 28);
            _flightSessions.DropDownStyle = ComboBoxStyle.DropDownList;
            _flightSessions.DropDownWidth = 700;
            _flightSessions.Enabled = false;
            _flightSessions.SelectedIndexChanged += (sender, args) =>
                _startButton.Enabled = _flightSessions.SelectedItem != null;
            _flightSessions.SelectionChangeCommitted += async (sender, args) =>
                await StartMonitoringAsync();

            _refreshButton.Text = "Refresh";
            _refreshButton.SetBounds(430, 233, 100, 30);
            _refreshButton.Enabled = false;
            _refreshButton.Click += async (sender, args) => await RefreshSessionsAsync();

            _startButton.Text = "Retry selected flight";
            _startButton.Left = 12;
            _startButton.Top = 275;
            _startButton.Width = 150;
            _startButton.Enabled = false;
            _startButton.Click += async (sender, args) => await StartMonitoringAsync();

            _status.AutoSize = false;
            _status.Left = 12;
            _status.Top = 315;
            _status.Width = 520;
            _status.Height = 70;
            _status.Text = "Sign in to see your active flight sessions.";

            Controls.Add(fields);
            Controls.Add(_rememberCredentials);
            Controls.Add(_signInButton);
            Controls.Add(_signOutButton);
            Controls.Add(sessionLabel);
            Controls.Add(_flightSessions);
            Controls.Add(_refreshButton);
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

        private void LoadSettings()
        {
            try
            {
                ClientSettings settings = _settingsStore.Load();
                if (settings == null)
                {
                    return;
                }

                _rememberCredentials.Checked = true;
                string configuredUrl = Environment.GetEnvironmentVariable("FLIGHTCAREER_API_URL");
                if (configuredUrl == null)
                {
                    _apiUrl.Text = settings.ApiUrl;
                }
                if (Uri.TryCreate(settings.ApiUrl, UriKind.Absolute, out Uri savedUrl)
                    && Uri.TryCreate(_apiUrl.Text, UriKind.Absolute, out Uri currentUrl)
                    && savedUrl == currentUrl)
                {
                    _username.Text = settings.Username;
                    _password.Text = settings.Password;
                    _usingSavedPassword = true;
                }
            }
            catch (Exception exception) when (IsSettingsException(exception))
            {
                ShowSettingsError("Could not load saved credentials", exception);
            }
        }

        private void ClearSavedPassword()
        {
            if (_usingSavedPassword)
            {
                _usingSavedPassword = false;
                _password.Clear();
            }
        }

        private static bool IsSettingsException(Exception exception)
        {
            return exception is IOException || exception is UnauthorizedAccessException
                || exception is CryptographicException || exception is SerializationException
                || exception is SecurityException || exception is XmlException;
        }

        private void ShowSettingsError(string message, Exception exception)
        {
            MessageBox.Show(this, message + ": " + exception.Message, "FlightCareer Telemetry",
                MessageBoxButtons.OK, MessageBoxIcon.Warning);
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

        private async Task SignInAsync()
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

            _accountUsername = _username.Text.Trim();
            _accountPassword = _password.Text;
            if (string.IsNullOrWhiteSpace(_accountUsername) || _accountPassword.Length == 0)
            {
                SetStatus("Enter your FlightCareer username and password.");
                return;
            }

            var baseAddress = new Uri(apiUrl.TrimEnd('/') + "/");
            if (_httpClient.BaseAddress != baseAddress)
            {
                _httpClient.Dispose();
                _httpClient = new HttpClient { BaseAddress = baseAddress };
            }
            _signInButton.Enabled = false;
            _apiUrl.Enabled = false;
            _username.Enabled = false;
            _password.Enabled = false;
            _rememberCredentials.Enabled = false;
            _status.Text = "Signing in to FlightCareer...";

            try
            {
                _accessToken = await ApiClient.LoginAsync(
                    _httpClient,
                    _accountUsername,
                    _accountPassword);
                if (_rememberCredentials.Checked)
                {
                    try
                    {
                        _settingsStore.Save(new ClientSettings
                        {
                            ApiUrl = baseAddress.AbsoluteUri,
                            Username = _accountUsername,
                            Password = _accountPassword
                        });
                    }
                    catch (Exception exception) when (IsSettingsException(exception))
                    {
                        ShowSettingsError("Could not save credentials", exception);
                    }
                }
                _signOutButton.Enabled = true;
                await RefreshSessionsAsync();
            }
            catch (Exception exception) when (IsApiException(exception))
            {
                SetAuthenticationControlsEnabled(true);
                ReportApiError("Sign-in failed", exception);
            }
        }

        private void SignOut()
        {
            _accessToken = null;
            _accountUsername = null;
            _accountPassword = null;
            _flightSessions.Items.Clear();
            _flightSessions.Enabled = false;
            _refreshButton.Enabled = false;
            _startButton.Enabled = false;
            _signOutButton.Enabled = false;
            SetAuthenticationControlsEnabled(true);
            SetStatus("Sign in to see your active flight sessions.");
        }

        private void SetAuthenticationControlsEnabled(bool enabled)
        {
            _apiUrl.Enabled = enabled;
            _username.Enabled = enabled;
            _password.Enabled = enabled;
            _rememberCredentials.Enabled = enabled;
            _signInButton.Enabled = enabled;
        }

        private async Task<T> WithReauthenticationAsync<T>(Func<string, Task<T>> request)
        {
            try
            {
                return await request(_accessToken);
            }
            catch (ApiRequestException exception)
                when (exception.StatusCode == HttpStatusCode.Unauthorized)
            {
                _accessToken = await ApiClient.LoginAsync(
                    _httpClient, _accountUsername, _accountPassword);
                return await request(_accessToken);
            }
        }

        private async Task RefreshSessionsAsync()
        {
            _refreshButton.Enabled = false;
            _signOutButton.Enabled = false;
            _startButton.Enabled = false;
            _flightSessions.Enabled = false;
            _flightSessions.Items.Clear();
            SetStatus("Loading active flight sessions...");
            try
            {
                FlightSessionOption[] sessions = await WithReauthenticationAsync(
                    token => ApiClient.GetActiveFlightSessionsAsync(_httpClient, token));
                _flightSessions.Items.AddRange(sessions);
                _flightSessions.Enabled = sessions.Length > 0;
                SetStatus(sessions.Length == 0
                    ? "No active flight sessions. Start one on the dashboard, then refresh."
                    : "Select a flight session to start monitoring.");
            }
            catch (Exception exception) when (IsApiException(exception))
            {
                ReportApiError("Could not load flight sessions", exception);
            }
            finally
            {
                _refreshButton.Enabled = true;
                _signOutButton.Enabled = true;
            }
        }

        private async Task StartMonitoringAsync()
        {
            var selected = _flightSessions.SelectedItem as FlightSessionOption;
            if (selected == null || !Guid.TryParse(selected.FlightSessionId, out Guid flightSessionId))
            {
                SetStatus("Select an active flight session.");
                return;
            }

            _startButton.Enabled = false;
            _flightSessions.Enabled = false;
            _refreshButton.Enabled = false;
            _signOutButton.Enabled = false;
            SetStatus("Loading flight configuration...");
            bool monitoring = false;
            try
            {
                _preflightConfig = await WithReauthenticationAsync(
                    token => ApiClient.GetFlightPreflightConfigAsync(
                        _httpClient, token, selected.FlightSessionId));
                if (_preflightConfig == null || !Guid.TryParse(
                    _preflightConfig.FlightSessionId,
                    out Guid configuredFlightId)
                    || configuredFlightId != flightSessionId)
                {
                    throw new InvalidDataException(
                        "The API returned configuration for a different flight session.");
                }
                if (_preflightConfig.MissionKind == "passenger"
                    && (_preflightConfig.PassengerStationIndexes == null
                        || _preflightConfig.PassengerStationIndexes.Length == 0))
                {
                    SetStatus("Configure passenger seat stations on this aircraft in the dashboard.");
                    return;
                }
                if (_preflightConfig.MissionKind == "cargo"
                    && (_preflightConfig.CargoStationIndexes == null
                        || _preflightConfig.CargoStationIndexes.Length == 0))
                {
                    SetStatus("Configure cargo stations on this aircraft in the dashboard.");
                    return;
                }
                _activeFlightSessionId = flightSessionId.ToString("D");
                monitoring = true;
                _reconnectTimer.Start();
                SetStatus("Connecting to Microsoft Flight Simulator...");
                TryConnect();
            }
            catch (Exception exception) when (IsApiException(exception))
            {
                ReportApiError("Could not start monitoring", exception);
            }
            finally
            {
                if (!monitoring)
                {
                    _flightSessions.Enabled = true;
                    _refreshButton.Enabled = true;
                    _signOutButton.Enabled = true;
                    _startButton.Enabled = _flightSessions.SelectedItem != null;
                }
            }
        }

        private static bool IsApiException(Exception exception)
        {
            return exception is ApiRequestException || exception is HttpRequestException
                || exception is TaskCanceledException || exception is SerializationException
                || exception is InvalidDataException || exception is XmlException;
        }

        private void ReportApiError(string action, Exception exception)
        {
            SetStatus(action + ": " + exception.Message);
            Log(action + ": " + exception.Message);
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
                _payloadRequestStations.Clear();
                _payloadStationReadings.Clear();
                foreach (int stationIndex in ConfiguredStationIndexes())
                {
                    int definitionId = PayloadDefinitionId(stationIndex);
                    uint requestId = PayloadRequestId(stationIndex);
                    var definition = (Definitions)definitionId;
                    client.AddToDataDefinition(
                        definition,
                        "PAYLOAD STATION WEIGHT:" + stationIndex,
                        "pounds",
                        SIMCONNECT_DATATYPE.FLOAT64,
                        0,
                        SimConnect.SIMCONNECT_UNUSED);
                    client.RegisterDataDefineStruct<PayloadStationData>(definition);
                    _payloadRequestStations.Add(requestId, stationIndex);
                    client.RequestDataOnSimObject(
                        (Requests)requestId,
                        definition,
                        SimConnect.SIMCONNECT_OBJECT_ID_USER,
                        SIMCONNECT_PERIOD.SECOND,
                        SIMCONNECT_DATA_REQUEST_FLAG.DEFAULT,
                        0,
                        0,
                        0);
                }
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
                "ATC ID",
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
            if (sender != _simConnect)
            {
                return;
            }

            if (_payloadRequestStations.TryGetValue(data.dwRequestID, out int stationIndex))
            {
                PayloadStationData payload = (PayloadStationData)data.dwData[0];
                _payloadStationReadings[stationIndex] = new PayloadStationCache
                {
                    WeightKg = payload.WeightPounds * 0.45359237,
                    ReceivedAtUtc = DateTime.UtcNow
                };
                return;
            }
            if (data.dwRequestID != (uint)Requests.Aircraft)
            {
                return;
            }

            AircraftData aircraft = (AircraftData)data.dwData[0];
            if (!TryReadPayloadStations(out PayloadStationReading[] payloadStations))
            {
                SetStatus("Waiting for current payload station readings from MSFS...");
                return;
            }
            var sample = new TelemetrySample
            {
                Timestamp = DateTime.UtcNow.ToString("O", CultureInfo.InvariantCulture),
                AircraftTitle = aircraft.Title,
                AircraftRegistration = aircraft.Registration,
                PayloadStations = payloadStations,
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

            LogTelemetry(sample);
            await SendTelemetryAsync(sample, _connectionGeneration);
        }

        private void LogTelemetry(TelemetrySample sample)
        {
            var cargoIndexes = new HashSet<int>(_preflightConfig.CargoStationIndexes ?? new int[0]);
            PayloadStationReading[] cargoReadings = sample.PayloadStations
                .Where(reading => cargoIndexes.Contains(reading.StationIndex))
                .ToArray();
            string cargoStations = cargoReadings.Length == 0
                ? "none"
                : string.Join(", ", cargoReadings.Select(reading => string.Format(
                    CultureInfo.InvariantCulture,
                    "#{0}: {1:F2} kg ({2:F2} lb)",
                    reading.StationIndex,
                    reading.WeightKg,
                    reading.WeightKg / 0.45359237)));
            double cargoKg = cargoReadings.Sum(reading => reading.WeightKg);
            string requiredCargo = _preflightConfig.MissionKind == "cargo"
                ? string.Format(
                    CultureInfo.InvariantCulture,
                    " | required cargo {0} kg",
                    _preflightConfig.CargoKg ?? "unavailable")
                : "";
            Log(string.Format(
                CultureInfo.InvariantCulture,
                "{0} | registration {1} (assigned {2}) | {3:F5}, {4:F5} | {5:F0} ft | {6:F1} kt | fuel {7:F1}% | engine {8} | on-ground {9} | cargo stations {10} | cargo total {11:F2} kg ({12:F2} lb){13}",
                sample.AircraftTitle,
                string.IsNullOrWhiteSpace(sample.AircraftRegistration)
                    ? "<missing>"
                    : sample.AircraftRegistration,
                string.IsNullOrWhiteSpace(_preflightConfig.AircraftRegistration)
                    ? "<missing>"
                    : _preflightConfig.AircraftRegistration,
                sample.Latitude,
                sample.Longitude,
                sample.AltitudeFeet,
                sample.GroundspeedKnots,
                sample.FuelPercent,
                sample.EngineRunning,
                sample.OnGround,
                cargoStations,
                cargoKg,
                cargoKg / 0.45359237,
                requiredCargo));
        }

        private IEnumerable<int> ConfiguredStationIndexes()
        {
            return (_preflightConfig.PassengerStationIndexes ?? new int[0])
                .Concat(_preflightConfig.CargoStationIndexes ?? new int[0])
                .Distinct()
                .OrderBy(index => index);
        }

        private bool TryReadPayloadStations(out PayloadStationReading[] readings)
        {
            DateTime now = DateTime.UtcNow;
            var result = new List<PayloadStationReading>();
            foreach (int stationIndex in ConfiguredStationIndexes())
            {
                if (!_payloadStationReadings.TryGetValue(
                    stationIndex,
                    out PayloadStationCache cached)
                    || (now - cached.ReceivedAtUtc).TotalSeconds > 3)
                {
                    readings = null;
                    return false;
                }

                result.Add(new PayloadStationReading
                {
                    StationIndex = stationIndex,
                    WeightKg = cached.WeightKg
                });
            }

            readings = result.ToArray();
            return true;
        }

        private static int PayloadDefinitionId(int stationIndex)
        {
            return 100 + stationIndex;
        }

        private static uint PayloadRequestId(int stationIndex)
        {
            return (uint)(100 + stationIndex);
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
                SetStatus(string.Format(
                    CultureInfo.InvariantCulture,
                    "Telemetry accepted: {0} | {1:F5}, {2:F5} | {3:F0} ft | {4:F1} kt",
                    sample.AircraftTitle,
                    sample.Latitude,
                    sample.Longitude,
                    sample.AltitudeFeet,
                    sample.GroundspeedKnots));
            }
            catch (ApiRequestException exception)
                when (exception.StatusCode == HttpStatusCode.Conflict
                    && exception.Message.Contains("Preflight check failed:"))
            {
                SetStatus("Waiting for flight conditions: " + exception.Message);
                Log("Preflight check not passed; will retry with the next sample: "
                    + exception.Message);
            }
            catch (ApiRequestException exception)
            {
                _telemetryUploadsPaused = true;
                SetStatus("Telemetry upload paused: " + exception.Message);
                Log("FlightCareer rejected telemetry; uploads paused: " + exception.Message);
            }
            catch (HttpRequestException exception)
            {
                SetStatus("Could not reach FlightCareer; retrying telemetry...");
                Log("Telemetry upload failed; the next sample will retry: " + exception.Message);
            }
            catch (TaskCanceledException exception)
            {
                SetStatus("FlightCareer request timed out; retrying telemetry...");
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
            _payloadRequestStations.Clear();
            _payloadStationReadings.Clear();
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

        private sealed class PayloadStationCache
        {
            public double WeightKg { get; set; }
            public DateTime ReceivedAtUtc { get; set; }
        }

        [StructLayout(LayoutKind.Sequential, Pack = 1)]
        private struct PayloadStationData
        {
            public double WeightPounds;
        }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Ansi, Pack = 1)]
        private struct AircraftData
        {
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
            public string Title;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)]
            public string Registration;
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
