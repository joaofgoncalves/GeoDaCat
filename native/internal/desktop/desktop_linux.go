// Package desktop does what GeoDaCat needs from a Linux desktop, of which there are many. What one
// of them lacks is said in the terminal.
package desktop

import (
	"errors"
	"fmt"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"syscall"
	"time"

	"github.com/godbus/dbus/v5"
)

// Browsers that can show a page as a window without tabs.
var browsers = []string{
	"google-chrome-stable", "google-chrome", "chromium", "chromium-browser", "microsoft-edge-stable",
	"microsoft-edge", "brave-browser-stable", "brave-browser", "brave", "vivaldi-stable", "vivaldi",
}

const (
	startPatience = 5 * time.Second // a browser that fails does so by then
	askPatience   = 3 * time.Minute
)

// HasScreen says whether programs can open windows.
func HasScreen() bool { return os.Getenv("DISPLAY") != "" || os.Getenv("WAYLAND_DISPLAY") != "" }

// HasBus says whether the programs of this session can talk to each other. Asking the library
// would start such a bus where there is none.
func HasBus() bool {
	if address := os.Getenv("DBUS_SESSION_BUS_ADDRESS"); address != "" {
		return address != "disabled:"
	}
	_, err := os.Stat(filepath.Join(os.Getenv("XDG_RUNTIME_DIR"), "bus"))
	return os.Getenv("XDG_RUNTIME_DIR") != "" && err == nil
}

// OpenWindow shows the interface in a window without tabs, or in the default browser.
func OpenWindow(url string) {
	if !HasScreen() {
		log.Printf("no screen, so nothing was opened. The address is %s", url)
		return
	}
	go func() {
		for _, name := range inOrder(defaultBrowser()) {
			program, err := exec.LookPath(name)
			if err != nil {
				continue
			}
			if err = start(program, "--app="+url, "--class=geodacat"); err == nil {
				return
			}
			log.Printf("%s did not open a window: %v", name, err)
		}
		Open(url)
	}()
}

// inOrder puts the browser first that the user has chosen, when it is one of ours.
func inOrder(chosen string) []string {
	ordered := slices.Clone(browsers)
	slices.SortStableFunc(ordered, func(a, b string) int {
		return rank(a, chosen) - rank(b, chosen)
	})
	return ordered
}

func rank(name, chosen string) int {
	maker, _, _ := strings.Cut(name, "-")
	if chosen != "" && strings.HasPrefix(chosen, maker) {
		return 0
	}
	return 1
}

// defaultBrowser is a name such as firefox.desktop, or "".
func defaultBrowser() string {
	said, err := exec.Command("xdg-settings", "get", "default-web-browser").Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(said))
}

// start gives a program a session of its own, so that it stays when we go.
func start(program string, arguments ...string) error {
	cmd := exec.Command(program, arguments...)
	cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
	cmd.Dir = "/"
	if err := cmd.Start(); err != nil {
		return err
	}
	ended := make(chan error, 1)
	go func() { ended <- cmd.Wait() }()
	select {
	case err := <-ended:
		return err
	case <-time.After(startPatience):
		return nil
	}
}

// Open does what a double-click does: opens a folder or a web address.
func Open(target string) {
	if !HasScreen() {
		log.Printf("no screen, so %s was not opened", target)
		return
	}
	go func() {
		err := start("xdg-open", target)
		if err != nil {
			err = start("gio", "open", target)
		}
		if err != nil {
			log.Printf("could not open %s: %v", target, err)
			ShowInfo("No program was found to open it. Please open this in your browser:\n" + target)
		}
	}()
}

// ShowError tells the user what went wrong.
func ShowError(message string) { tell("error", "dialog-error", message) }

// ShowInfo tells the user something that is not a problem.
func ShowInfo(message string) { tell("info", "geodacat", message) }

func tell(kind, icon, message string) {
	fmt.Fprintln(os.Stderr, message)
	if !HasScreen() {
		return
	}
	message = plain(message)
	for _, command := range dialogs(kind, message) {
		if err := exec.Command(command[0], command[1:]...).Run(); err == nil || !errors.Is(err, exec.ErrNotFound) {
			return
		}
	}
	if err := notify(icon, message, nil, nil); err != nil {
		log.Printf("the user could not be told: %v", err)
	}
}

// Ask shows a question. Without a clear Yes the answer is No.
func Ask(question string) bool {
	if !HasScreen() {
		return false
	}
	question = plain(question)
	for _, command := range dialogs("question", question) {
		err := exec.Command(command[0], command[1:]...).Run()
		if err == nil {
			return true
		}
		if !errors.Is(err, exec.ErrNotFound) {
			return false
		}
	}
	answer := make(chan string, 1)
	if err := notify("dialog-question", question, []string{"yes", "Yes", "no", "No"}, answer); err != nil {
		log.Printf("the user could not be asked: %v", err)
		return false
	}
	return <-answer == "yes"
}

// plain keeps text of other computers short and free of what dialogs take for formatting.
func plain(text string) string {
	if letters := []rune(text); len(letters) > 1500 {
		text = string(letters[:1500]) + "…"
	}
	return strings.NewReplacer("<", "‹", ">", "›", "&", "+", "\\n", "\\ n").Replace(text)
}

// dialogs are the commands of the programs that desktops bring for this, the fitting one first.
func dialogs(kind, message string) [][]string {
	zenity := []string{"zenity", "--" + kind, "--title=GeoDaCat", "--no-markup", "--width=420", "--text=" + message}
	kinds := map[string]string{"error": "--error", "info": "--msgbox", "question": "--warningyesno"}
	kdialog := []string{"kdialog", "--title", "GeoDaCat", kinds[kind], message}
	if kind == "question" {
		zenity = append(zenity, "--default-cancel", "--ok-label=Yes", "--cancel-label=No")
	}
	if strings.Contains(os.Getenv("XDG_CURRENT_DESKTOP"), "KDE") {
		return [][]string{kdialog, zenity}
	}
	return [][]string{zenity, kdialog}
}

// notify shows a message of the desktop, with buttons when an answer is wanted.
func notify(icon, message string, buttons []string, answer chan<- string) error {
	if !HasBus() {
		return errors.New("this session has no bus")
	}
	bus, err := dbus.ConnectSessionBus()
	if err != nil {
		return err
	}
	const place = "org.freedesktop.Notifications"
	if buttons == nil {
		buttons = []string{}
	}
	signals := make(chan *dbus.Signal, 10)
	if err := bus.AddMatchSignal(dbus.WithMatchInterface(place)); err != nil {
		bus.Close()
		return err
	}
	bus.Signal(signals)
	var number uint32
	err = bus.Object(place, "/org/freedesktop/Notifications").Call(place+".Notify", 0,
		"GeoDaCat", uint32(0), icon, "GeoDaCat", message, buttons,
		map[string]dbus.Variant{"urgency": dbus.MakeVariant(byte(2))}, int32(0)).Store(&number)
	if err != nil || answer == nil {
		bus.Close()
		return err
	}
	go func() {
		defer bus.Close()
		deadline := time.After(askPatience)
		for {
			select {
			case signal := <-signals:
				if signal == nil {
					answer <- ""
					return
				}
				if len(signal.Body) != 2 || signal.Body[0] != number {
					continue
				}
				if key, ok := signal.Body[1].(string); ok && signal.Name == place+".ActionInvoked" {
					answer <- key
					return
				}
				if signal.Name == place+".NotificationClosed" {
					answer <- ""
					return
				}
			case <-deadline:
				answer <- ""
				return
			}
		}
	}()
	return nil
}
