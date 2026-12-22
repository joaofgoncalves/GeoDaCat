package main

import "testing"

func TestTheWindowOpensAsSoonAsItCan(t *testing.T) {
	var opened []string
	failed := 0
	o := &opener{open: func(url string) { opened = append(opened, url) }, fail: func() { failed++ }}

	o.changed("http://a") // started in the background: nobody asked
	o.changed("")
	o.show()
	o.show()
	if len(opened) != 0 {
		t.Fatal("opened without a server")
	}
	o.changed("http://b")
	o.changed("") // a restart of the server opens no second window
	o.changed("http://c")
	if len(opened) != 1 || opened[0] != "http://b" {
		t.Fatalf("opened %v", opened)
	}
	o.show()
	if len(opened) != 2 || failed != 0 {
		t.Fatalf("opened %v, %d failures", opened, failed)
	}
}

func TestAServerThatNeverStartsIsNoSecret(t *testing.T) {
	failed := 0
	o := &opener{open: func(string) { t.Fatal("opened") }, fail: func() { failed++ }}
	o.gaveUp() // started in the background: nobody is waiting for a window
	if failed != 0 {
		t.Fatal("a message out of the blue")
	}
	o.show()
	o.show()
	if failed != 2 {
		t.Fatalf("%d messages", failed)
	}
	waiting := &opener{open: o.open, fail: o.fail, wanted: true}
	waiting.gaveUp()
	waiting.gaveUp()
	if failed != 3 {
		t.Fatalf("%d messages", failed)
	}
}
