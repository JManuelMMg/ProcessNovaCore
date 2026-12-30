// ProcessNova para Windows: ventana propia que muestra el sistema con el motor WebView2.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace ProcessNova
{
    internal static class Program
    {
        [STAThread]
        private static void Main()
        {
            // Una sola ventana: dos cajas a la vez sobre la misma sesión se pisan la venta.
            using (var only = new Mutex(true, "AxtarGet.ProcessNova", out bool first))
            {
                if (!first)
                {
                    MessageBox.Show("ProcessNova ya está abierto. Búscalo en la barra de tareas.", "ProcessNova");
                    return;
                }
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.Run(new MainWindow());
            }
        }
    }

    internal sealed class MainWindow : Form
    {
        // ?app=1 hace que el servidor mantenga la sesión 30 días (static/js/pn-app.js).
        private const string Home = "https://processnovacore.onrender.com/sales/pos/?app=1";
        private const string RuntimeDownload = "https://go.microsoft.com/fwlink/p/?LinkId=2124703";
        private readonly WebView2 view = new WebView2 { Dock = DockStyle.Fill };

        public MainWindow()
        {
            Text = "ProcessNova";
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            ClientSize = new Size(1200, 760);
            MinimumSize = new Size(480, 600);
            StartPosition = FormStartPosition.CenterScreen;
            WindowState = FormWindowState.Maximized;
            Controls.Add(view);
            Load += async (sender, args) =>
            {
                try
                {
                    var data = Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ProcessNova");
                    var environment = await CoreWebView2Environment.CreateAsync(null, data);
                    await view.EnsureCoreWebView2Async(environment);
                    view.CoreWebView2.DocumentTitleChanged += (s, e) => Text = view.CoreWebView2.DocumentTitle;
                    view.CoreWebView2.NavigationCompleted += Completed;
                    view.CoreWebView2.Navigate(Home);
                }
                catch (WebView2RuntimeNotFoundException)
                {
                    var answer = MessageBox.Show(
                        "Falta un componente de Windows (Microsoft Edge WebView2). ¿Descargarlo ahora?",
                        "ProcessNova", MessageBoxButtons.YesNo);
                    if (answer == DialogResult.Yes) Process.Start(RuntimeDownload);
                    Close();
                }
                catch (Exception error)
                {
                    MessageBox.Show("ProcessNova no pudo abrir: " + error.Message, "ProcessNova");
                    Close();
                }
            };
        }

        // Sin internet y sin la caja guardada: una pantalla con «Reintentar» en vez del error del motor.
        private void Completed(object sender, CoreWebView2NavigationCompletedEventArgs e)
        {
            if (e.IsSuccess) return;
            switch (e.WebErrorStatus)
            {
                case CoreWebView2WebErrorStatus.Disconnected:
                case CoreWebView2WebErrorStatus.HostNameNotResolved:
                case CoreWebView2WebErrorStatus.CannotConnect:
                case CoreWebView2WebErrorStatus.ServerUnreachable:
                case CoreWebView2WebErrorStatus.Timeout:
                    view.CoreWebView2.NavigateToString(
                        "<meta charset='utf-8'><body style='font-family:Segoe UI,sans-serif;text-align:center;padding-top:20vh'>" +
                        "<h1>Sin conexión</h1><p>Revisa tu internet y vuelve a intentar.</p>" +
                        "<p><a href='" + Home + "'>Reintentar</a></p>");
                    break;
            }
        }
    }
}
