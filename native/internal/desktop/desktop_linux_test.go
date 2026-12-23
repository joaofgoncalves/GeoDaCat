package desktop

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// programs makes a desktop that has only these programs. They write down how they were called.
func programs(t *testing.T, scripts map[string]string) (called func() string) {
	t.Helper()
	folder := t.TempDir()
	notes := filepath.Join(folder, "notes")
	for name, rest := range scripts {
		script := "#!/bin/sh\necho \"" + name + " $*\" >> \"" + notes + "\"\n" + rest + "\n"
		if err := os.WriteFile(filepath.Join(folder, name), []byte(script), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	t.Setenv("PATH", folder)
	t.Setenv("DISPLAY", ":77")
	t.Setenv("DBUS_SESSION_BUS_ADDRESS", "disabled:")
	t.Setenv("XDG_CURRENT_DESKTOP", "")
	return func() string {
		for range 60 {
			if content, err := os.ReadFile(notes); err == nil && strings.HasSuffix(string(content), "\n") {
				time.Sleep(150 * time.Millisecond)
				content, _ = os.ReadFile(notes)
				return string(content)
			}
			time.Sleep(50 * time.Millisecond)
		}
		return ""
	}
}

func TestTheChosenBrowserComesFirst(t *testing.T) {
	called := programs(t, map[string]string{
		"google-chrome": "", "brave-browser": "", "xdg-open": "",
		"xdg-settings": "echo brave-browser.desktop",
	})
	OpenWindow("http://127.0.0.1:8737")
	if said := called(); !strings.Contains(said, "brave-browser --app=http://127.0.0.1:8737") ||
		strings.Contains(said, "google-chrome") || strings.Contains(said, "xdg-open") {
		t.Error(said)
	}
}

func TestABrowserThatFailsLeavesNobodyWithoutAWindow(t *testing.T) {
	called := programs(t, map[string]string{"chromium-browser": "exit 1", "xdg-open": ""})
	OpenWindow("http://127.0.0.1:8737")
	if said := called(); !strings.Contains(said, "xdg-open http://127.0.0.1:8737") {
		t.Error(said)
	}
}

func TestOnlyAClearYesCounts(t *testing.T) {
	for script, want := range map[string]bool{"exit 0": true, "exit 1": false, "exit 255": false} {
		programs(t, map[string]string{"zenity": script})
		if Ask("Open?") != want {
			t.Errorf("%s gave %v", script, !want)
		}
	}
	programs(t, nil)
	if Ask("Open?") {
		t.Error("nobody could be asked, and it was taken for a Yes")
	}
}

func TestTextOfOthersIsNoFormatting(t *testing.T) {
	called := programs(t, map[string]string{"kdialog": ""})
	ShowError("<img src='http://x'> & more " + strings.Repeat("x", 5000))
	if said := called(); strings.ContainsAny(said, "<>&") || len(said) > 1700 {
		t.Error(said)
	}
}
