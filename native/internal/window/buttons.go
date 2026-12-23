//go:build windows

package window

import (
	"unsafe"

	"golang.org/x/sys/windows"
)

// buttons are the three in the corner: smaller, full size, close.
type buttons struct {
	window  *window
	handle  windows.HWND
	height  int // of the toolbar of the page, once it has said so
	active  bool
	hot     uintptr // where the mouse is, as Windows names the places
	pressed uintptr
}

const (
	buttonWidth = 46 // as in other programs
	barHeight   = 44
)

var places = [3]uintptr{htMinimise, htMaximise, htClose}

func (b *buttons) width() int { return len(places) * b.window.scaled(buttonWidth) }

// high leaves the line below the toolbar to the page.
func (b *buttons) high() int {
	if b.height > 0 {
		return b.height
	}
	return b.window.scaled(barHeight) - 1
}

func buttonsProc(handle windows.HWND, kind uint32, wide, long uintptr) uintptr {
	b := current.buttons
	switch kind {
	case wmNcHitTest:
		return b.find(int32(int16(long)), int32(int16(long>>16)))
	case wmNcMouseMove:
		if b.hot != wide {
			b.hot = wide
			invalidate.Call(uintptr(handle), 0, 0)
			const whenLeaving, outsideClient = 2, 0x10
			track := mouseTrack{flags: whenLeaving | outsideClient, window: handle}
			track.size = uint32(unsafe.Sizeof(track))
			trackMouse.Call(uintptr(unsafe.Pointer(&track)))
		}
	case wmNcMouseLeave:
		b.hot, b.pressed = 0, 0
		invalidate.Call(uintptr(handle), 0, 0)
	case wmNcLButtonDown, wmNcLDouble:
		if wide == htTop || wide == htTopRight {
			sendMessage.Call(uintptr(current.handle), uintptr(kind), wide, long)
			return 0
		}
		b.pressed = wide
		invalidate.Call(uintptr(handle), 0, 0)
		return 0 // Windows would draw buttons of its own
	case wmNcLButtonUp:
		if b.pressed == wide {
			b.press(wide)
		}
		b.pressed = 0
		invalidate.Call(uintptr(handle), 0, 0)
		return 0
	case wmEraseBkgnd:
		return 1
	case wmPaint:
		var p paint
		context, _, _ := beginPaint.Call(uintptr(handle), uintptr(unsafe.Pointer(&p)))
		b.paint(windows.Handle(context))
		endPaint.Call(uintptr(handle), uintptr(unsafe.Pointer(&p)))
		return 0
	}
	answer, _, _ := defWindowProc.Call(uintptr(handle), uintptr(kind), wide, long)
	return answer
}

// find says what lies at a place on the screen.
func (b *buttons) find(x, y int32) uintptr {
	var area windows.Rect
	getWindowRect.Call(uintptr(b.handle), uintptr(unsafe.Pointer(&area)))
	edge := int32(b.window.scaled(edgeHeight))
	if !isZoomed(b.window.handle) && y < area.Top+edge {
		if x >= area.Right-2*edge {
			return htTopRight
		}
		return htTop
	}
	one := (area.Right - area.Left) / int32(len(places))
	return places[min(max((x-area.Left)/max(one, 1), 0), int32(len(places)-1))]
}

func (b *buttons) press(place uintptr) {
	target, command := uintptr(b.window.handle), uintptr(0)
	switch {
	case place == htClose:
		postMessage.Call(target, wmClose, 0, 0)
		return
	case place == htMinimise:
		command = scMinimise
	case isZoomed(b.window.handle):
		command = scRestore
	default:
		command = scMaximise
	}
	postMessage.Call(target, wmSysCommand, command, 0)
}

// The signs of Windows, by their numbers in its own font.
const (
	signMinimise = 0xE921
	signMaximise = 0xE922
	signRestore  = 0xE923
	signClose    = 0xE8BB
)

func (b *buttons) paint(context windows.Handle) {
	look := b.window.look
	var area windows.Rect
	getClientRect.Call(uintptr(b.handle), uintptr(unsafe.Pointer(&area)))
	fill(context, area, look.Back)
	font := signFont(context, b.window.scaled(10))
	before, _, _ := selectObject.Call(uintptr(context), font)
	one := area.Right / int32(len(places))
	signs := [3]rune{signMinimise, signMaximise, signClose}
	if isZoomed(b.window.handle) {
		signs[1] = signRestore
	}
	for i, place := range places {
		spot := windows.Rect{Left: int32(i) * one, Right: int32(i+1) * one, Bottom: area.Bottom}
		text := look.Text
		if !b.active && b.hot != place {
			text = look.Back.towards(look.Text, 45)
		}
		if b.hot == place {
			share := 10
			if b.pressed == place {
				share = 18
			}
			back := look.Back.towards(look.Text, share)
			if place == htClose {
				back, text = colour{0xc4, 0x2b, 0x1c}, colour{0xff, 0xff, 0xff}
				if b.pressed == place {
					back = back.towards(look.Back, 15)
				}
			}
			fill(context, spot, back)
		}
		write(context, string(signs[i]), spot, text, inMiddle)
	}
	selectObject.Call(uintptr(context), before)
	deleteObject.Call(font)
}

// signFont is that of Windows 11, or the older one with the same signs.
func signFont(context windows.Handle, size int) uintptr {
	for _, name := range []string{"Segoe Fluent Icons", "Segoe MDL2 Assets"} {
		font := namedFont(name, size)
		before, _, _ := selectObject.Call(uintptr(context), font)
		var got [64]uint16
		getTextFace.Call(uintptr(context), uintptr(len(got)), uintptr(unsafe.Pointer(&got[0])))
		selectObject.Call(uintptr(context), before)
		if windows.UTF16ToString(got[:]) == name || name == "Segoe MDL2 Assets" {
			return font
		}
		deleteObject.Call(font)
	}
	return 0
}

func namedFont(name string, size int) uintptr {
	face, _ := windows.UTF16PtrFromString(name)
	const anySet, smooth = 1, 5
	font, _, _ := createFont.Call(uintptr(-size), 0, 0, 0, 400, 0, 0, 0, anySet, 0, 0, smooth, 0,
		uintptr(unsafe.Pointer(face)))
	return font
}

const (
	atLeft   = 0
	inMiddle = 1
)

func write(context windows.Handle, text string, area windows.Rect, c colour, side uintptr) {
	const transparent = 1
	setBkMode.Call(uintptr(context), transparent)
	setTextColor.Call(uintptr(context), uintptr(c.ref()))
	letters, _ := windows.UTF16FromString(text)
	const middle, oneLine, asItIs = 4, 0x20, 0x800
	drawText.Call(uintptr(context), uintptr(unsafe.Pointer(&letters[0])), uintptr(len(letters)-1),
		uintptr(unsafe.Pointer(&area)), side|middle|oneLine|asItIs)
}
