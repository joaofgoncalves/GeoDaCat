//go:build windows

package window

import (
	"unsafe"

	"golang.org/x/sys/windows"
)

var current *window // Windows calls plain functions, which find their window here

func (w *window) create(class string) error {
	current = w
	w.buttons = &buttons{window: w}
	handle, err := newWindow(class, 0, wsOverlapped|wsClipChild, 0,
		windows.NewCallback(frameProc), "GeoDaCat")
	if err != nil {
		return err
	}
	w.handle = handle
	if w.edge, err = newWindow(class+" edge", wsExLayered|wsExNoRedirection, wsChild|wsClipSibl, handle,
		windows.NewCallback(edgeProc), ""); err != nil {
		return err
	}
	const byAlpha = 2
	setLayered.Call(uintptr(w.edge), 0, 255, byAlpha)
	if w.buttons.handle, err = newWindow(class+" buttons", 0, wsChild|wsVisible|wsClipSibl, handle,
		windows.NewCallback(buttonsProc), ""); err != nil {
		return err
	}
	w.applyLook()
	// The frame has its usual size until it is asked again.
	setWindowPos.Call(uintptr(handle), 0, 0, 0, 0, 0, swpFrameChanged|swpNoMove|swpNoSize|swpNoZOrder|swpNoActivate)
	w.putBack()
	w.arrange()
	w.opened = true
	return nil
}

func (w *window) dpi() int {
	dpi, _, _ := getDpi.Call(uintptr(w.handle))
	return max(int(dpi), 96)
}

func (w *window) scaled(size int) int { return size * w.dpi() / 96 }

// putBack shows the window where it was the last time. The first time it takes most of the screen.
func (w *window) putBack() {
	place := placement{show: swShowNormal}
	place.size = uint32(unsafe.Sizeof(place))
	if w.look.hasPlace() {
		place.normal = windows.Rect{Left: w.look.Left, Top: w.look.Top, Right: w.look.Right, Bottom: w.look.Bottom}
		if w.look.Maximised {
			place.show = swShowMaximised
		}
	} else {
		monitor, _, _ := monitorOf.Call(uintptr(w.handle), 1)
		info := monitorInfo{}
		info.size = uint32(unsafe.Sizeof(info))
		getMonitorInfo.Call(monitor, uintptr(unsafe.Pointer(&info)))
		wide, high := info.inside.Right-info.inside.Left, info.inside.Bottom-info.inside.Top
		width := min(int32(w.scaled(1440)), wide*9/10)
		height := min(int32(w.scaled(900)), high*9/10)
		place.normal = windows.Rect{Left: (wide - width) / 2, Top: (high - height) / 2}
		place.normal.Right, place.normal.Bottom = place.normal.Left+width, place.normal.Top+height
		if width < int32(w.scaled(1100)) {
			place.show = swShowMaximised
		}
	}
	setWindowPlace.Call(uintptr(w.handle), uintptr(unsafe.Pointer(&place)))
}

func (w *window) remember() {
	place := placement{}
	place.size = uint32(unsafe.Sizeof(place))
	if yes, _, _ := getWindowPlace.Call(uintptr(w.handle), uintptr(unsafe.Pointer(&place))); yes == 0 {
		return
	}
	const restoreToMaximised = 2
	w.look.Left, w.look.Top = place.normal.Left, place.normal.Top
	w.look.Right, w.look.Bottom = place.normal.Right, place.normal.Bottom
	w.look.Maximised = isZoomed(w.handle) || (isIconic(w.handle) && place.flags&restoreToMaximised != 0)
	w.look.write(w.file)
}

// applyLook gives frame and buttons the colours of the page.
func (w *window) applyLook() {
	const darkMode = 20
	dark := uint32(0)
	if w.look.Back.isDark() {
		dark = 1
	}
	dwmSetAttribute.Call(uintptr(w.handle), darkMode, uintptr(unsafe.Pointer(&dark)), unsafe.Sizeof(dark))
	invalidate.Call(uintptr(w.buttons.handle), 0, 0)
	if w.view != nil {
		w.view.setBackground(w.look.Ground)
	}
}

// arrange puts the page and our own parts in their places.
func (w *window) arrange() {
	var area windows.Rect
	getClientRect.Call(uintptr(w.handle), uintptr(unsafe.Pointer(&area)))
	if w.view != nil && area.Right > 0 {
		page := area
		if w.plain {
			page.Top = int32(w.buttons.high())
			invalidate.Call(uintptr(w.handle), 0, 1)
		}
		w.view.place(page)
	}
	width := w.buttons.width()
	setWindowPos.Call(uintptr(w.buttons.handle), 0, uintptr(area.Right-int32(width)), 0,
		uintptr(width), uintptr(w.buttons.high()), swpNoActivate|swpShowWindow)
	visible := uintptr(swpShowWindow)
	if isZoomed(w.handle) {
		visible = swpHideWindow
	}
	setWindowPos.Call(uintptr(w.edge), 0, 0, 0, uintptr(area.Right), uintptr(w.scaled(edgeHeight)), swpNoActivate|visible)
	invalidate.Call(uintptr(w.buttons.handle), 0, 0)
}

const edgeHeight = 4

func frameProc(handle windows.HWND, kind uint32, wide, long uintptr) uintptr {
	w := current
	if w.handle == 0 { // still being made
		w.handle = handle
	}
	switch kind {
	case wmNcCalcSize:
		if wide != 0 {
			return w.withoutBar(handle, wide, (*windows.Rect)(at(long)))
		}
	case wmSize:
		if w.opened {
			const minimised = 1
			if w.view != nil {
				w.view.show(wide != minimised)
			}
			if wide != minimised {
				w.arrange()
			}
		}
		return 0
	case wmMove:
		if w.view != nil {
			w.view.controller.call(controllerParentMoved)
		}
	case wmSetFocus:
		if w.view != nil {
			w.view.controller.call(controllerMoveFocus, 0)
		}
		return 0
	case wmActivate:
		w.buttons.active = wide&0xffff != 0
		invalidate.Call(uintptr(w.buttons.handle), 0, 0)
	case wmGetMinMax:
		(*minMax)(at(long)).minTrack = point{int32(w.scaled(480)), int32(w.scaled(360))}
		return 0
	case wmDpiChanged:
		to := (*windows.Rect)(at(long))
		setWindowPos.Call(uintptr(handle), 0, uintptr(to.Left), uintptr(to.Top),
			uintptr(to.Right-to.Left), uintptr(to.Bottom-to.Top), swpNoZOrder|swpNoActivate)
		w.arrange()
		w.tellRoom()
		return 0
	case wmEraseBkgnd:
		w.paint(windows.Handle(wide))
		return 1
	case wmNcHitTest:
		answer, _, _ := defWindowProc.Call(uintptr(handle), uintptr(kind), wide, long)
		if answer == htClient && w.plain {
			return htCaption // the page covers everything else
		}
		return answer
	case wmCopyData:
		content := (*copied)(at(long))
		w.message(content.kind, windows.ByteSliceToString(unsafe.Slice(content.data, content.size)))
		return 1
	case wmTimer:
		killTimer.Call(uintptr(handle), wide)
		switch {
		case wide == closeTimer:
			destroyWindow.Call(uintptr(handle))
		case wide == barTimer:
			w.useBar()
		case w.view != nil && !w.closing:
			w.view.navigate(w.home.String())
		}
		return 0
	case wmClose:
		w.close(true)
		return 0
	case wmDestroy:
		w.remember()
		if w.view != nil {
			w.view.controller.call(controllerClose)
			w.view = nil
		}
		postQuitMessage.Call(0)
		return 0
	}
	answer, _, _ := defWindowProc.Call(uintptr(handle), uintptr(kind), wide, long)
	return answer
}

// paint is what one sees where the page is not: all of the window at the start, and the bar when
// the page has none.
func (w *window) paint(context windows.Handle) {
	var area windows.Rect
	getClientRect.Call(uintptr(w.handle), uintptr(unsafe.Pointer(&area)))
	bar := area
	bar.Bottom = int32(w.buttons.high())
	area.Top = bar.Bottom
	fill(context, area, w.look.Ground)
	fill(context, bar, w.look.Back)
	if !w.plain {
		return
	}
	bar.Left = int32(w.scaled(14))
	font := namedFont("Segoe UI", w.scaled(13))
	before, _, _ := selectObject.Call(uintptr(context), font)
	write(context, "GeoDaCat", bar, w.look.Text, atLeft)
	selectObject.Call(uintptr(context), before)
	deleteObject.Call(font)
}

// withoutBar gives the room of the title bar to the page, and keeps the borders and the shadow.
func (w *window) withoutBar(handle windows.HWND, wide uintptr, area *windows.Rect) uintptr {
	top := area.Top
	answer, _, _ := defWindowProc.Call(uintptr(handle), wmNcCalcSize, wide, uintptr(unsafe.Pointer(area)))
	area.Top = top
	if isZoomed(handle) { // a window that fills the screen reaches over its edges
		dpi := uintptr(w.dpi())
		frame, _, _ := metricsForDpi.Call(smCySizeFr, dpi)
		padding, _, _ := metricsForDpi.Call(smCxPaddedBo, dpi)
		area.Top += int32(frame + padding)
	}
	return answer
}

// edgeProc is the strip at the top edge. The page would get the mouse there otherwise.
func edgeProc(handle windows.HWND, kind uint32, wide, long uintptr) uintptr {
	switch kind {
	case wmNcHitTest:
		return htTop
	case wmNcLButtonDown, wmNcLDouble:
		sendMessage.Call(uintptr(current.handle), uintptr(kind), wide, long)
		return 0
	}
	answer, _, _ := defWindowProc.Call(uintptr(handle), uintptr(kind), wide, long)
	return answer
}

// systemKey does what Windows does for every window with a title bar.
func (w *window) systemKey(key int32) bool {
	const f4, space = 0x73, 0x20
	switch key {
	case f4:
		postMessage.Call(uintptr(w.handle), wmClose, 0, 0)
		return true
	case space:
		var area windows.Rect
		getWindowRect.Call(uintptr(w.handle), uintptr(unsafe.Pointer(&area)))
		menu, _, _ := getSystemMenu.Call(uintptr(w.handle), 0)
		const returnChoice = 0x0100
		chosen, _, _ := trackPopup.Call(menu, returnChoice, uintptr(area.Left+int32(w.scaled(12))),
			uintptr(area.Top+int32(w.buttons.high())), 0, uintptr(w.handle), 0)
		if chosen != 0 {
			postMessage.Call(uintptr(w.handle), wmSysCommand, chosen, 0)
		}
		return true
	}
	return false
}

func fill(context windows.Handle, area windows.Rect, c colour) {
	brush, _, _ := createSolidBrush.Call(uintptr(c.ref()))
	fillRect.Call(uintptr(context), uintptr(unsafe.Pointer(&area)), brush)
	deleteObject.Call(brush)
}

// at reads what Windows left at an address that came with a message.
func at(address uintptr) unsafe.Pointer {
	return *(*unsafe.Pointer)(unsafe.Pointer(&address))
}
