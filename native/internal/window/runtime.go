//go:build windows

package window

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

// ErrUnavailable means that this computer has no WebView2 runtime. Windows 11 always brings it.
var ErrUnavailable = errors.New("the WebView2 runtime is not installed")

const runtimeKey = `SOFTWARE\Microsoft\EdgeUpdate\ClientState\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}`

// findRuntime returns the library that Microsoft's own loader would choose.
func findRuntime() (string, error) {
	for _, root := range []registry.Key{registry.LOCAL_MACHINE, registry.CURRENT_USER} {
		key, err := registry.OpenKey(root, runtimeKey, registry.QUERY_VALUE|registry.WOW64_32KEY)
		if err != nil {
			continue
		}
		folder, _, err := key.GetStringValue("EBWebView")
		key.Close()
		if err != nil {
			continue
		}
		library := filepath.Join(folder, "EBWebView", "x64", "EmbeddedBrowserWebView.dll")
		if _, err := os.Stat(library); err == nil {
			return library, nil
		}
	}
	return "", ErrUnavailable
}

// createEnvironment starts the runtime. done is called from the message loop.
func createEnvironment(folder string, done func(environment *unknown, err error)) error {
	path, err := findRuntime()
	if err != nil {
		return err
	}
	library, err := windows.LoadLibraryEx(path, 0, windows.LOAD_WITH_ALTERED_SEARCH_PATH)
	if err != nil {
		return fmt.Errorf("%w: %v", ErrUnavailable, err)
	}
	// Every program that is linked with Microsoft's static loader calls this same function.
	create, err := windows.GetProcAddress(library, "CreateWebViewEnvironmentWithOptionsInternal")
	if err != nil {
		return fmt.Errorf("%w: %v", ErrUnavailable, err)
	}
	place, err := windows.UTF16PtrFromString(folder)
	if err != nil {
		return err
	}
	const checkRunning, installed = 1, 0
	return result(create, checkRunning, installed, uintptr(unsafe.Pointer(place)), 0,
		newHandler("{4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d}", func(code uintptr, environment *unknown) {
			if int32(code) < 0 || environment == nil {
				done(nil, fmt.Errorf("the web view did not start: 0x%08x", uint32(code)))
				return
			}
			environment.call(addRef)
			done(environment, nil)
		}))
}
