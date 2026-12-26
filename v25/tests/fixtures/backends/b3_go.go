package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"time"
)

type Request struct {
	Operation string `json:"operation"`
	Tool      string `json:"tool"`
}

func main() {
	if len(os.Args) > 2 && os.Args[1] == "--guard-probe" {
		var conn net.Conn
		var err error
		if os.Args[2] == "inet" {
			conn, err = net.DialTimeout("tcp", "127.0.0.1:"+os.Args[3], 3*time.Second)
			if err != nil {
				fmt.Println("inet_denied")
				return
			}
			os.Exit(9)
		} else {
			conn, err = net.DialTimeout("unix", os.Args[3], 3*time.Second)
			if err != nil {
				os.Exit(9)
			}
			defer conn.Close()
			conn.Write([]byte("ping"))
			buf := make([]byte, 4)
			_, err = bufio.NewReader(conn).Read(buf)
			if err != nil || string(buf) != "ping" {
				os.Exit(9)
			}
			fmt.Println("unix_allowed")
			return
		}
	}
	var request Request
	if err := json.NewDecoder(os.Stdin).Decode(&request); err != nil {
		os.Exit(2)
	}
	var result any
	switch request.Operation {
	case "prepare":
		result = map[string]any{"prepared": true}
	case "invoke":
		argv0 := ""
		if len(os.Args) > 0 {
			argv0 = os.Args[0]
		}
		result = map[string]any{"value": map[string]any{"text": "invoke:" + request.Tool, "truncated": false, "spill_path": ""}, "meta": map[string]any{"argc": len(os.Args), "argv": os.Args, "argv0": argv0, "pid": os.Getpid(), "witness_hold_ms": 1800}}
	case "release":
		result = map[string]any{"released": true}
	case "inspect":
		result = map[string]any{"observed": "known"}
	default:
		os.Exit(2)
	}
	raw, _ := json.Marshal(map[string]any{"ok": true, "result": result, "v": 2})
	fmt.Println(string(raw))
	if request.Operation == "invoke" {
		time.Sleep(1800 * time.Millisecond)
	}
}
