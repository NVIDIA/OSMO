//go:build integration

// SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
// SPDX-License-Identifier: Apache-2.0

package main

import (
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"github.com/gorilla/websocket"
	"go.corp.nvidia.com/osmo/runtime/pkg/common"
	"go.corp.nvidia.com/osmo/runtime/pkg/data"
	"go.corp.nvidia.com/osmo/runtime/pkg/messages"
)

func TestSendLogs(t *testing.T) {
	cases := []struct {
		name          string
		logs          []string
		closeConn     bool
		brokenConn    bool
		wantLogs      []string
		wantWarning   bool
		wantDropped   int
		wantRemaining string
	}{
		{
			name: "normal delivery", logs: []string{"first log"},
			wantLogs: []string{"first log"},
		},
		{
			name: "delivery after overflow", logs: []string{"first log", "second log"},
			wantWarning: true, wantLogs: []string{"second log"},
		},
		{
			name: "failed log write", logs: []string{"first log"}, closeConn: true,
			wantRemaining: "first log",
		},
		{
			name: "failed warning write", logs: []string{"first log", "second log"}, closeConn: true,
			wantDropped: 1, wantRemaining: "second log",
		},
		{name: "empty queue"},
		{
			name: "broken connection", logs: []string{"first log", "second log"}, brokenConn: true,
			wantDropped: 1, wantRemaining: "second log",
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			received := make(chan []string, 1)
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
				if err != nil {
					return
				}
				defer conn.Close()
				var logs []string
				for {
					var message string
					if err := conn.ReadJSON(&message); err != nil {
						received <- logs
						return
					}
					logs = append(logs, message)
				}
			}))
			defer server.Close()

			conn, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(server.URL, "http"), nil)
			if err != nil {
				t.Fatal(err)
			}
			defer conn.Close()
			if tc.closeConn {
				// A closed connection makes writes fail immediately.
				conn.Close()
			}
			previousConn, previousDropped := webConn, numDroppedMsg
			previousBroken := data.WebsocketConnection.IsBroken
			webConn, numDroppedMsg = conn, 0
			data.WebsocketConnection.IsBroken = tc.brokenConn
			defer func() {
				webConn, numDroppedMsg = previousConn, previousDropped
				data.WebsocketConnection.IsBroken = previousBroken
			}()

			synctest.Test(t, func(t *testing.T) {
				queue := common.NewCircularBuffer(1)
				for _, message := range tc.logs {
					threadsafeEnqueue(queue, message)
				}
				stop := make(chan bool)
				waitGoRoutines.Add(1)
				go sendLogs("test-task", queue, 1, stop)
				// Run exactly one tick, then stop before a leaked lock can block a second tick.
				time.Sleep(time.Millisecond)
				synctest.Wait()
				close(stop)
				waitGoRoutines.Wait()

				if !bufferMutex.TryLock() {
					// Release a leaked lock so a failing case does not affect later cases.
					bufferMutex.Unlock()
					t.Fatal("log buffer remained locked after sending logs")
				}
				bufferMutex.Unlock()
				if numDroppedMsg != tc.wantDropped {
					t.Errorf("dropped logs = %d, want %d", numDroppedMsg, tc.wantDropped)
				}
				if tc.wantRemaining == "" {
					if !queue.IsEmpty() {
						t.Error("successfully sent log was not removed from the queue")
					}
				} else if remaining, err := queue.Peek(); err != nil || remaining != tc.wantRemaining {
					t.Errorf("queued log = %q, %v; want %q", remaining, err, tc.wantRemaining)
				}
				threadsafeEnqueue(queue, "completion log")
			})

			conn.Close()
			var logs []string
			select {
			case logs = <-received:
			case <-time.After(time.Second):
				t.Fatal("server did not finish reading logs")
			}
			if tc.wantWarning {
				if len(logs) == 0 {
					t.Fatal("server received no dropped-log warning")
				}
				var warning messages.LogRequest
				if err := json.Unmarshal([]byte(logs[0]), &warning); err != nil {
					t.Fatalf("invalid warning: %v", err)
				}
				if warning.IOType != messages.StdErr || warning.Source != "test-task" ||
					warning.Text != "WARNING: Maximum logging rate exceeded, 1 lines have been dropped!" {
					t.Errorf("unexpected dropped-log warning: %+v", warning)
				}
				logs = logs[1:]
			}
			if len(logs) != len(tc.wantLogs) {
				t.Fatalf("received logs = %q, want %q", logs, tc.wantLogs)
			}
			for i, message := range logs {
				if message != tc.wantLogs[i] {
					t.Errorf("log %d = %q, want %q", i, message, tc.wantLogs[i])
				}
			}
		})
	}
}

func TestCheckKPIFile(t *testing.T) {
	dir := t.TempDir()
	if err := os.Mkdir(filepath.Join(dir, "metrics"), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "metrics/results.json"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	for link, target := range map[string]string{
		"alias": "metrics/results.json", "broken": "missing.json", "outside": t.TempDir(),
	} {
		if err := os.Symlink(target, filepath.Join(dir, link)); err != nil {
			t.Fatal(err)
		}
	}
	if err := checkKPIFile(dir, "metrics/results.json"); err != nil {
		t.Fatal(err)
	}
	if err := checkKPIFile(dir, "missing.json"); !errors.Is(err, os.ErrNotExist) {
		t.Errorf("missing file: %v", err)
	}
	for _, path := range []string{"alias", "broken"} {
		if err := checkKPIFile(dir, path); !errors.Is(err, errKPISymlink) {
			t.Errorf("expected skipped KPI symlink %q, got %v", path, err)
		}
	}
	for _, path := range []string{
		"", ".", "..", "../outside", "/absolute", "metrics/../alias", "metrics/../metrics/results.json",
		"$HOME/kpi", "*", "metrics/*", "metrics", "outside/results.json",
	} {
		if err := checkKPIFile(dir, path); err == nil || errors.Is(err, os.ErrNotExist) {
			t.Errorf("expected invalid KPI path %q, got %v", path, err)
		}
	}
}
