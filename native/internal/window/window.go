//go:build windows

// Package window shows the interface in a window of its own. Its page draws the toolbar up to the
// top edge; only the three buttons in the corner are ours, so that they work in every state of the
// page and Windows can offer its layouts over the middle one.
package window

import (
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/url"
	"path/filepath"
	"runtime"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Options say which window to open.
type Options struct {
	URL    string
	Folder string // for what the web view keeps, and for the place of the window
	Name   string // tells the windows of different catalogues apart
}

// window is the only one of this process, because its functions are called by Windows.
type window struct {
	handle  windows.HWND
	view    *view
	buttons *buttons
	edge    windows.HWND // a thin strip at the top, to pull the window larger
	file    string
	look    look
	home    *url.URL
	failed  error
	closing bool
	opened  bool
	heardOf bool // the page has said how its toolbar looks
	plain   bool // it does not, so the window has a bar of its own
}

const (
	comeForward = 1 // kinds of messages that other processes send
	goAway      = 2

	closePatience = 4 * time.Second
	barPatience   = 1500 * time.Millisecond
	tryAgainAfter = 4 * time.Second
	closeTimer    = 1
	barTimer      = 2
	againTimer    = 3
)

// Run opens the window, or brings the one of that name forward, and returns when it is closed.
func Run(o Options) error {
	runtime.LockOSThread() // a window belongs to the thread that made it
	home, err := url.Parse(o.URL)
	if err != nil || home.Host == "" {
		return fmt.Errorf("this is not an address: %q", o.URL)
	}
	class := className(o.Name)
	if known := findWindow(class); known != 0 {
		LetComeForward()
		send(known, comeForward, o.URL)
		return nil
	}
	if _, err := findRuntime(); err != nil {
		return err
	}
	if err := windows.CoInitializeEx(0, windows.COINIT_APARTMENTTHREADED); err != nil {
		return err
	}
	w := &window{file: filepath.Join(o.Folder, "window.json"), home: home}
	w.look = readLook(w.file)
	if err := w.create(class); err != nil {
		return err
	}
	err = openView(w.handle, filepath.Join(o.Folder, "window"), w, func(v *view, err error) {
		if err != nil {
			w.fail(err)
			return
		}
		w.view, v.home = v, w.home
		v.setBackground(w.look.Back)
		w.arrange()
		v.navigate(w.home.String())
		v.controller.call(controllerMoveFocus, 0)
	})
	if err != nil {
		w.fail(err)
	}
	loop()
	return w.failed
}

// Close asks the window of that name to close, and says whether there was one.
func Close(name string) bool {
	known := findWindow(className(name))
	if known != 0 {
		send(known, goAway, "")
	}
	return known != 0
}

func className(name string) string { return "GeoDaCat window " + name }

// LetComeForward passes on the right to stand before other windows. Windows gives it only to the
// program that the user has just clicked.
func LetComeForward() { allowForeground.Call(anyProcess) }

func (w *window) fail(err error) {
	if w.failed == nil {
		w.failed = err
	}
	destroyWindow.Call(uintptr(w.handle))
}

func (w *window) lost() {
	w.fail(errors.New("the web view stopped"))
}

// ---------- what the page says ----------

// said is a message of the page. It can change how the window looks and nothing else.
type said struct {
	Bar *struct {
		Back   colour `json:"back"`
		Text   colour `json:"text"`
		Height int    `json:"height"` // in real pixels
	} `json:"bar"`
	Ground *colour `json:"ground"`
	Hello  bool    `json:"hello"` // the page listens now
}

func (w *window) heard(text string) {
	var message said
	if err := json.Unmarshal([]byte(text), &message); err != nil {
		log.Printf("a message of the page was not understood: %v", err)
		return
	}
	if bar := message.Bar; bar != nil {
		w.heardOf, w.plain = true, false
		w.look.Back, w.look.Text = bar.Back, bar.Text
		w.buttons.height = min(max(bar.Height, 0), w.scaled(200))
		if message.Ground != nil {
			w.look.Ground = *message.Ground
		}
		w.applyLook()
		w.arrange()
	}
	if message.Hello {
		w.tellRoom()
	}
}

// tellRoom says how much of the toolbar the buttons cover.
func (w *window) tellRoom() {
	if w.view != nil {
		w.view.tell(fmt.Sprintf(`{"buttons":%d}`, w.buttons.width()))
	}
}

// arrived is called when a page has loaded: ours, or the empty one on the way out.
func (w *window) arrived(well bool) {
	switch {
	case w.closing:
		destroyWindow.Call(uintptr(w.handle))
	case !well: // the computer with the catalogue may be asleep
		w.useBar()
		setTimer.Call(uintptr(w.handle), againTimer, uintptr(tryAgainAfter.Milliseconds()), 0)
	default:
		w.tellRoom()
		// An older catalogue on another computer does not know of this window.
		setTimer.Call(uintptr(w.handle), barTimer, uintptr(barPatience.Milliseconds()), 0)
	}
}

// useBar gives the window a bar to hold it by, when the page has none that serves as one.
func (w *window) useBar() {
	if !w.heardOf && !w.plain {
		w.plain = true
		w.arrange()
	}
}

// close lets the page save first. It leaves by going to an empty page, so that the page can ask as
// it does in a browser. Whoever closes twice does not want to wait.
func (w *window) close(patient bool) {
	if w.view == nil || w.view.broken || (w.closing && patient) {
		destroyWindow.Call(uintptr(w.handle))
		return
	}
	w.closing = true
	if !patient {
		setTimer.Call(uintptr(w.handle), closeTimer, uintptr(closePatience.Milliseconds()), 0)
	}
	if w.view.navigate(blank) != nil {
		destroyWindow.Call(uintptr(w.handle))
	}
}

// message comes from another process of ours.
func (w *window) message(kind uintptr, text string) {
	switch kind {
	case comeForward:
		if target, err := url.Parse(text); err == nil && target.Host != "" && target.Host != w.home.Host {
			w.home = target
			if w.view != nil {
				w.view.home = target
				w.view.navigate(text)
			}
		}
		if isIconic(w.handle) {
			showWindow.Call(uintptr(w.handle), swRestore)
		}
		setForeground.Call(uintptr(w.handle))
	case goAway:
		w.close(false)
	}
}

func (w *window) setTitle(title string) {
	if text, err := windows.UTF16PtrFromString(title); err == nil {
		setWindowText.Call(uintptr(w.handle), uintptr(unsafe.Pointer(text)))
	}
}
