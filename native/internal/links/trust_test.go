package links

import (
	"os"
	"path/filepath"
	"slices"
	"testing"
)

func TestTrustIsRemembered(t *testing.T) {
	folder := filepath.Join(t.TempDir(), "São")
	first := LoadTrusted(folder)
	if first.has("pc:8737") {
		t.Error("nobody is trusted at first")
	}
	for _, host := range []string{"pc:8737", "nas:80", "pc:8737"} {
		if err := first.add(host); err != nil {
			t.Fatal(err)
		}
	}
	if again := LoadTrusted(folder); !slices.Equal(again.Hosts, []string{"pc:8737", "nas:80"}) {
		t.Errorf("remembered %v", again.Hosts)
	}
	for _, content := range []string{"{", `{"hosts": ["evil/../x", "a b"]}`} {
		os.WriteFile(filepath.Join(folder, "trusted.json"), []byte(content), 0o644)
		if damaged := LoadTrusted(folder); len(damaged.Hosts) != 0 {
			t.Errorf("%s gave %v", content, damaged.Hosts)
		}
	}
}
