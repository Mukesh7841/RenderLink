"""System notifications (Mac: Notification Center, Windows: toast). Never raises."""
import subprocess

from . import config


def _esc(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def send(title, message):
    try:
        if config.IS_MAC:
            subprocess.Popen(["osascript", "-e", 'display notification "%s" with title "%s" sound name "Glass"'
                              % (_esc(message), _esc(title))], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif config.IS_WIN:
            t = title.replace("'", "''")
            m = message.replace("'", "''")
            ps = (
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null;"
                "$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
                "$t = $x.GetElementsByTagName('text'); $t.Item(0).AppendChild($x.CreateTextNode('%s')) > $null;"
                "$t.Item(1).AppendChild($x.CreateTextNode('%s')) > $null;"
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('RenderLink').Show([Windows.UI.Notifications.ToastNotification]::new($x))"
            ) % (t, m)
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    except Exception:
        pass
