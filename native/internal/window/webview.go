//go:build windows

package window

import (
	"fmt"
	"log"
	"net/url"
	"os"
	"strings"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"

	"geodacat/native/internal/desktop"
)

// Places in the tables of the interfaces, from Microsoft's WebView2.idl.
const (
	environmentCreateController = 3

	controllerPutIsVisible    = 4
	controllerPutBounds       = 6
	controllerMoveFocus       = 12
	controllerAddAccelerator  = 19
	controllerParentMoved     = 23
	controllerClose           = 24
	controllerGetView         = 25
	controller2PutBackground  = 27
	viewGetSettings           = 3
	viewNavigate              = 5
	viewAddNavigationStarting = 7
	viewAddNavigationDone     = 15
	viewAddProcessFailed      = 25
	viewReload                = 31
	viewPostText              = 33
	viewAddMessage            = 34
	viewAddNewWindow          = 44
	viewAddTitleChanged       = 46
	viewGetTitle              = 48

	settingsPutStatusBar    = 10
	settingsPutDevTools     = 12
	settingsPutHostObjects  = 16
	settings4PutPasswords   = 26
	settings4PutForms       = 28
	settings6PutSwipe       = 32
	settings8PutReputation  = 36
	settings9PutTitleRegion = 38
)

// view is the web page inside the window.
type view struct {
	controller, page *unknown
	home             *url.URL // everything else opens in the browser of the user
	broken           bool     // its process is gone
}

// call for functions that are not part of an object.
//
//go:uintptrescapes
func result(function uintptr, arguments ...uintptr) error {
	code, _, _ := syscall.SyscallN(function, arguments...)
	if int32(code) < 0 {
		return fmt.Errorf("the web view answered 0x%08x", uint32(code))
	}
	return nil
}

// openView fills the window with a page. done is called from the message loop.
func openView(parent windows.HWND, folder string, w *window, done func(*view, error)) error {
	return createEnvironment(folder, func(environment *unknown, err error) {
		if err != nil {
			done(nil, err)
			return
		}
		err = environment.call(environmentCreateController, uintptr(parent),
			newHandler("{6c4819f3-c9b7-4260-8127-c9f5bde7f68c}", func(code uintptr, controller *unknown) {
				if int32(code) < 0 || controller == nil {
					done(nil, fmt.Errorf("the web view did not open: 0x%08x", uint32(code)))
					return
				}
				controller.call(addRef)
				page, err := controller.object(controllerGetView)
				if err != nil {
					done(nil, err)
					return
				}
				v := &view{controller: controller, page: page}
				v.configure()
				v.listen(w)
				done(v, nil)
			}))
		if err != nil {
			done(nil, err)
		}
	})
}

// configure leaves out what a browser has and a program has not. Older runtimes lack the later
// settings, which is no reason to stop.
func (v *view) configure() {
	settings, err := v.page.object(viewGetSettings)
	if err != nil {
		log.Printf("the settings of the web view: %v", err)
		return
	}
	set := func(id string, place int, on uintptr) {
		target := settings
		if id != "" {
			if target, err = settings.as(id); err != nil {
				return
			}
			defer target.call(release)
		}
		target.call(place, on)
	}
	set("", settingsPutStatusBar, 0)
	set("", settingsPutHostObjects, 0)
	if os.Getenv("GEODACAT_DEVTOOLS") == "" {
		set("", settingsPutDevTools, 0)
	}
	set("{cb56846c-4168-4d53-b04f-03b6d6796ff2}", settings4PutPasswords, 0)
	set("{cb56846c-4168-4d53-b04f-03b6d6796ff2}", settings4PutForms, 0)
	set("{11cb3acd-9bc8-43b8-83bf-f40753714f87}", settings6PutSwipe, 0)
	// Asks Microsoft about addresses. Ours is this computer or one on the same network.
	set("{9e6b0e8f-86ad-4e81-8147-a9b5edb68650}", settings8PutReputation, 0)
	set("{0528a73b-e92d-49f4-927a-e547dddaa37d}", settings9PutTitleRegion, 1)
}

func (v *view) listen(w *window) {
	on := func(place int, id string, run func(args *unknown)) {
		var token int64
		err := v.page.call(place, newHandler(id, func(_ uintptr, args *unknown) { run(args) }),
			uintptr(unsafe.Pointer(&token)))
		if err != nil {
			log.Printf("the web view does not tell of an event: %v", err)
		}
	}
	on(viewAddNavigationStarting, "{9adbe429-f36d-432b-9ddc-f8881fbd76e3}", func(args *unknown) {
		const uri, putCancel = 3, 8
		if address := args.text(uri); !v.isHome(address) {
			args.call(putCancel, 1)
			openOutside(address)
			return
		}
		w.heardOf = false
	})
	on(viewAddNavigationDone, "{d33a35bf-1c49-4f98-93ab-006e0533fe1c}", func(args *unknown) {
		const isSuccess = 3
		w.arrived(args.number(isSuccess) != 0)
	})
	on(viewAddNewWindow, "{d4c185fe-c81c-4989-97af-2d3fa7ab5651}", func(args *unknown) {
		const uri, putHandled = 3, 6
		args.call(putHandled, 1)
		openOutside(args.text(uri))
	})
	on(viewAddTitleChanged, "{f5f2b923-953e-4042-9f95-f3a118e1afd4}", func(*unknown) {
		if title := v.page.text(viewGetTitle); title != "" && !strings.HasPrefix(title, "about:") {
			w.setTitle(title)
		}
	})
	on(viewAddMessage, "{57213f19-00e6-49fa-8e07-898ea01ecbd2}", func(args *unknown) {
		const source, text = 3, 5
		if v.isHome(args.text(source)) {
			w.heard(args.text(text))
		}
	})
	on(viewAddProcessFailed, "{79e0aea4-990b-42d9-aa1d-0fcc2e5bc7f1}", func(args *unknown) {
		const kind, browserGone, pageGone = 3, 0, 1
		switch args.number(kind) {
		case browserGone:
			v.broken = true
			w.lost()
		case pageGone:
			log.Print("the page of the window failed, loading it again")
			v.page.call(viewReload)
		}
	})
	var token int64
	v.controller.call(controllerAddAccelerator, newHandler("{b29c7e28-fa79-41a8-8e44-65811c76dcb2}",
		func(_ uintptr, args *unknown) {
			const kind, key, putHandled, systemKeyDown = 3, 4, 8, 2
			if args.number(kind) == systemKeyDown && w.systemKey(args.number(key)) {
				args.call(putHandled, 1)
			}
		}), uintptr(unsafe.Pointer(&token)))
}

// isHome says whether an address belongs to GeoDaCat itself.
func (v *view) isHome(address string) bool {
	if address == blank {
		return true
	}
	target, err := url.Parse(address)
	return err == nil && v.home != nil && target.Scheme == v.home.Scheme && target.Host == v.home.Host
}

// openOutside hands a web page to the browser. Anything else a page asks for is left alone.
func openOutside(address string) {
	if target, err := url.Parse(address); err == nil && (target.Scheme == "http" || target.Scheme == "https") {
		desktop.Open(address)
	}
}

const blank = "about:blank"

func (v *view) navigate(address string) error { return v.page.callText(viewNavigate, address) }

func (v *view) tell(message string) { v.page.callText(viewPostText, message) }

func (v *view) place(area windows.Rect) {
	v.controller.call(controllerPutBounds, uintptr(unsafe.Pointer(&area))) // large values go by address
}

func (v *view) show(visible bool) {
	on := uintptr(0)
	if visible {
		on = 1
	}
	v.controller.call(controllerPutIsVisible, on)
}

// setBackground is what one sees before the page is there, so that nothing flashes white.
func (v *view) setBackground(c colour) {
	if newer, err := v.controller.as("{c979903e-d4ca-4228-92eb-47ee3fa96eab}"); err == nil {
		defer newer.call(release)
		newer.call(controller2PutBackground, 0xff|uintptr(c.r)<<8|uintptr(c.g)<<16|uintptr(c.b)<<24)
	}
}
