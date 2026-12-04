using System;
using System.Net.Http;
using System.Windows.Forms;

namespace FlightCareer.TelemetryPoc
{
    internal static class Program
    {
        private static readonly HttpClient HttpClient = new HttpClient();

        [STAThread]
        private static void Main()
        {
            string apiUrl = Environment.GetEnvironmentVariable("FLIGHTCAREER_API_URL")
                ?? "http://127.0.0.1:8000/";

            if (!Uri.TryCreate(apiUrl, UriKind.Absolute, out Uri parsedApiUrl)
                || (parsedApiUrl.Scheme != Uri.UriSchemeHttp && parsedApiUrl.Scheme != Uri.UriSchemeHttps))
            {
                Console.Error.WriteLine("FLIGHTCAREER_API_URL must be an absolute HTTP(S) URL.");
                Environment.ExitCode = 1;
                return;
            }

            if (parsedApiUrl.Scheme != Uri.UriSchemeHttps && !parsedApiUrl.IsLoopback)
            {
                Console.Error.WriteLine(
                    "Use HTTPS for remote API URLs; HTTP is allowed only for loopback development.");
                Environment.ExitCode = 1;
                return;
            }

            HttpClient.BaseAddress = new Uri(apiUrl.TrimEnd('/') + "/");
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
            Application.ThreadException += (sender, args) =>
            {
                Console.Error.WriteLine("Unhandled UI exception: " + args.Exception);
                Environment.ExitCode = 1;
                Application.Exit();
            };
            AppDomain.CurrentDomain.UnhandledException += (sender, args) =>
            {
                Console.Error.WriteLine("Unhandled process exception: " + args.ExceptionObject);
                Environment.ExitCode = 1;
            };
            Application.Run(new TelemetryWindow(HttpClient));
        }
    }
}
