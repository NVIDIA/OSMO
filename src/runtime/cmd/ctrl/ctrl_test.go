//go:build integration

// SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
// SPDX-License-Identifier: Apache-2.0

package main

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"testing/synctest"
	"time"

	"github.com/gorilla/websocket"
	"go.corp.nvidia.com/osmo/runtime/pkg/common"
)

func TestSendLogsReleasesBufferAfterWarningWriteFailure(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
		if err != nil {
			return
		}
		conn.Close()
	}))
	defer server.Close()

	conn, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(server.URL, "http"), nil)
	if err != nil {
		t.Fatal(err)
	}
	// A closed connection makes the warning write fail immediately.
	conn.Close()
	previousConn, previousDropped := webConn, numDroppedMsg
	webConn, numDroppedMsg = conn, 0
	defer func() {
		webConn, numDroppedMsg = previousConn, previousDropped
	}()

	synctest.Test(t, func(t *testing.T) {
		queue := common.NewCircularBuffer(1)
		threadsafeEnqueue(queue, "first log")
		threadsafeEnqueue(queue, "second log")
		if numDroppedMsg != 1 {
			t.Fatalf("expected one dropped log, got %d", numDroppedMsg)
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
			// Release the leaked lock so a failing test does not affect later tests.
			bufferMutex.Unlock()
			t.Fatal("log buffer remained locked after a failed dropped-log warning")
		}
		bufferMutex.Unlock()
		threadsafeEnqueue(queue, "completion log")
	})
}
