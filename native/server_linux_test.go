package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// invented makes an installation whose Python is a script of ours.
func invented(t *testing.T, script string) layout {
	t.Helper()
	l := layout{app: filepath.Join(t.TempDir(), "Olá mundo"), data: filepath.Join(t.TempDir(), "São")}
	os.MkdirAll(filepath.Dir(l.python()), 0o755)
	if err := os.WriteFile(l.python(), []byte("#!/bin/sh\n"+script), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := l.prepare(); err != nil {
		t.Fatal(err)
	}
	t.Setenv("XDG_RUNTIME_DIR", "")
	return l
}

func wait(t *testing.T, what string, done func() bool) {
	t.Helper()
	for range 200 {
		if done() {
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatalf("waited in vain for: %s", what)
}

func TestTheServerStopsWithItsInputAndTakesItsHelpersAlong(t *testing.T) {
	l := invented(t, `sleep 600 & echo $! > "$PWD/helper"
echo '{"event": "ready", "url": "http://127.0.0.1:1"}'
cat > /dev/null
`)
	changes := make(chan string, 9)
	s := newSupervisor(l)
	s.start(func(url string) { changes <- url }, func() { t.Error("it gave up") })
	if url := <-changes; url != "http://127.0.0.1:1" {
		t.Fatalf("ready at %q", url)
	}
	if state, err := os.ReadFile(l.stateFile()); err != nil || !strings.Contains(string(state), "127.0.0.1:1") {
		t.Errorf("state %q, %v", state, err)
	}
	helper, _ := os.ReadFile(filepath.Join(l.data, "helper"))
	begun := time.Now()
	s.stop()
	if time.Since(begun) > stopPatience {
		t.Error("the server had to be ended by force")
	}
	wait(t, "the end of the helper", func() bool {
		state, err := os.ReadFile("/proc/" + strings.TrimSpace(string(helper)) + "/stat")
		return err != nil || strings.Contains(string(state), ") Z ")
	})
}

func TestACrashedServerStartsAgainAndQuitIsHeard(t *testing.T) {
	l := invented(t, `if [ ! -e "$PWD/again" ]; then touch "$PWD/again"; exit 3; fi
echo '{"event": "ready", "url": "http://127.0.0.1:2"}'
echo '{"event": "quit"}'
cat > /dev/null
`)
	quit := make(chan bool, 1)
	addresses := make(chan string, 9)
	s := newSupervisor(l)
	s.onQuit = func() { quit <- true }
	s.start(func(url string) { addresses <- url }, func() {})
	if first, second := <-addresses, <-addresses; first != "" || second != "http://127.0.0.1:2" {
		t.Errorf("%q, then %q", first, second)
	}
	select {
	case <-quit:
	case <-time.After(5 * time.Second):
		t.Error("the user cannot quit")
	}
	s.stop()
}

func TestOnlyOneCopyRunsAndOthersReachIt(t *testing.T) {
	l := invented(t, "")
	first, err := claimInstance(l)
	if first == nil || err != nil {
		t.Fatal(err)
	}
	shown, quit := make(chan bool, 1), make(chan bool, 1)
	go first.listen(func() { shown <- true }, func() {
		quit <- true
		first.lock.Close() // as our end does
	})
	if second, err := claimOrShow(l, true); second != nil || err != nil {
		t.Fatalf("a second copy: %v, %v", second, err)
	}
	<-shown
	other := layout{app: l.app, data: filepath.Join(t.TempDir(), "other")}
	if third, err := claimInstance(other); third == nil || err != nil {
		t.Errorf("another catalogue is refused: %v", err)
	}
	if err := quitRunningCopy(l, 5*time.Second); err != nil {
		t.Error(err)
	}
	<-quit
	if isRunning(l) || quitRunningCopy(l, time.Second) != nil {
		t.Error("it is said to run still")
	}
}

func TestACopyThatHasCrashedIsNoObstacle(t *testing.T) {
	l := invented(t, "")
	first, _ := claimInstance(l)
	door := l.whereabouts().Door
	first.lock.Close() // the door stays behind, as after kill -9
	if _, err := os.Stat(door); err != nil {
		t.Fatal(err)
	}
	if again, err := claimInstance(l); again == nil || err != nil {
		t.Errorf("no new start: %v", err)
	}
}

func TestACatalogueInUseOnAnotherComputerIsNamed(t *testing.T) {
	l := invented(t, "")
	first, _ := claimInstance(l)
	defer first.lock.Close()
	os.WriteFile(l.lockFile(), []byte(`{"computer": "lab-7.example", "door": "/nowhere"}`), 0o600)
	if _, err := claimInstance(l); err == nil || !strings.Contains(err.Error(), "lab-7.example") {
		t.Errorf("it says %v", err)
	}
}

func TestAFolderOfSomebodyElseIsNotUsed(t *testing.T) {
	open := filepath.Join(t.TempDir(), "open")
	os.Mkdir(open, 0o755)
	os.Chmod(open, 0o777)
	link := filepath.Join(t.TempDir(), "link")
	os.Symlink(t.TempDir(), link)
	for _, folder := range []string{open, link, "/", "/none"} {
		if isOurs(folder) {
			t.Errorf("%s was taken for a private folder", folder)
		}
	}
	t.Setenv("XDG_RUNTIME_DIR", open)
	if folder, err := runtimeFolder(); err != nil || folder == open || !isOurs(folder) {
		t.Errorf("%s, %v", folder, err)
	}
}

func TestSettingsOfOtherProgramsDoNotReachTheServer(t *testing.T) {
	l := layout{app: "/opt/geodacat", data: "/home/ana/.local/share/GeoDaCat"}
	env := strings.Join(l.environment([]string{
		"PATH=/usr/bin", "LD_LIBRARY_PATH=/old/lib", "LD_PRELOAD=/x.so", "PROJ_LIB=/old", "GDAL_DATA=/old",
		"PYTHONPATH=/old", "HOME=/home/ana", "FONTCONFIG_FILE=/old", "XDG_DATA_HOME=/data",
	}), "\n") + "\n"
	if strings.Contains(env, "/old") || strings.Contains(env, "LD_") {
		t.Errorf("foreign settings kept:\n%s", env)
	}
	for _, entry := range []string{"PATH=/opt/geodacat/runtime/bin:/usr/bin", "HOME=/home/ana",
		"XDG_DATA_HOME=/data", "GDAL_DATA=/opt/geodacat/runtime/share/gdal"} {
		if !strings.Contains(env, entry+"\n") {
			t.Errorf("%s is missing", entry)
		}
	}
	t.Setenv("APPIMAGE", "/home/ana/GeoDaCat.AppImage")
	if program() != "/home/ana/GeoDaCat.AppImage" {
		t.Error("an AppImage would not start again")
	}
}
