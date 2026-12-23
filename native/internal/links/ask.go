package links

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"syscall"
	"time"
)

var errNotHere = errors.New("this computer is not on your network")

func isNear(ip net.IP) bool { return ip.IsPrivate() || ip.IsLoopback() || ip.IsLinkLocalUnicast() }

// isOnThisNetwork looks a name up. Every address it has must belong to a private network.
func isOnThisNetwork(host string) bool {
	if name, _, err := net.SplitHostPort(host); err == nil {
		host = name
	}
	context, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	addresses, err := net.DefaultResolver.LookupIPAddr(context, host)
	if err != nil || len(addresses) == 0 {
		return false
	}
	for _, address := range addresses {
		if !isNear(address.IP) {
			return false
		}
	}
	return true
}

// nearby talks to computers on the private network only. The check is made for the connection
// itself, because a name can change its address after it was looked up. No proxy, no redirects.
var nearby = &http.Client{
	Timeout: 15 * time.Second,
	Transport: &http.Transport{
		Proxy: nil,
		DialContext: (&net.Dialer{Control: func(_, address string, _ syscall.RawConn) error {
			host, _, err := net.SplitHostPort(address)
			if err != nil || !isNear(net.ParseIP(host)) {
				return errNotHere
			}
			return nil
		}}).DialContext,
	},
	CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
}

// locationOf asks GeoDaCat on the other computer for the network path of a file.
func locationOf(l link) (string, error) {
	answer, err := nearby.Get("http://" + l.host + "/api/locations/" + l.uid)
	if err != nil {
		if errors.Is(err, errNotHere) {
			return "", errNotHere
		}
		return "", fmt.Errorf("GeoDaCat on %s does not answer", l.host)
	}
	defer answer.Body.Close()
	var content struct{ Path, Detail string }
	err = json.NewDecoder(io.LimitReader(answer.Body, 256*1024)).Decode(&content)
	if answer.StatusCode != http.StatusOK {
		if err == nil && content.Detail != "" {
			return "", errors.New(content.Detail)
		}
		return "", fmt.Errorf("GeoDaCat on %s could not answer (%d)", l.host, answer.StatusCode)
	}
	return content.Path, err
}
