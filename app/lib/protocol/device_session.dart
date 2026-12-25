import 'dart:async';

import '../ble/ble_adapter.dart';
import 'protocol.dart';
import 'shortcut.dart';

class SessionFailure implements Exception {
  const SessionFailure(
    this.message, {
    this.completed = 0,
    this.uncertain = false,
  });
  final String message;
  final int completed;
  final bool uncertain;
  SessionFailure withPrevious(int count) => SessionFailure(
    message,
    completed: completed + count,
    uncertain: uncertain,
  );
  @override
  String toString() => message;
}

class DeviceRejected extends SessionFailure {
  DeviceRejected(DeviceResponse response)
    : super(
        switch (response.result) {
          ResultCode.notArmed => 'Select Enable control in the Control tab.',
          ResultCode.usbUnavailable =>
            'Check the USB connection and unlock the host.',
          ResultCode.outputFailed =>
            'USB transfer was not confirmed. Inspect the host screen.',
          ResultCode.staleId => 'A repeated command was rejected. Inspect the screen and reconnect.',
          _ => 'Firmware rejected the command: ${response.result.name}.',
        },
        completed: response.completed,
        uncertain:
            response.result == ResultCode.outputFailed ||
            response.result == ResultCode.staleId,
      );
}

/// A session is never reused across connections. Uncertain actions are never retried.
class DeviceSession {
  DeviceSession(this.transport, {this.timeout = const Duration(seconds: 5)}) {
    _notifications = transport.notifications.listen(
      _onNotification,
      onError: (Object error) =>
          invalidate('BLE receive error. Inspect the host screen.'),
    );
    _disconnections = transport.disconnected.listen(
      (_) => invalidate(
        'BLE disconnected. Inspect the screen before starting another task.',
      ),
    );
  }

  final CommandTransport transport;
  final Duration timeout;
  late final StreamSubscription _notifications;
  late final StreamSubscription _disconnections;
  bool _usable = true;
  bool _busy = false;
  int _nextId = 1;
  Completer<DeviceResponse>? _pending;
  int? _pendingId;
  Operation? _pendingOperation;
  DeviceResponse? lastStatus;
  bool get busy => _busy;
  bool get usable => _usable && transport.connected;

  void _onNotification(List<int> data) {
    final pending = _pending;
    if (pending == null || pending.isCompleted) return;
    try {
      final response = DeviceResponse.decode(data);
      if (response.id != _pendingId) return;
      if (response.operation != _pendingOperation) {
        throw const FormatException(
          'The response belongs to a different operation.',
        );
      }
      pending.complete(response);
    } on FormatException catch (error) {
      invalidate(error.message);
    }
  }

  void invalidate(String message) {
    _usable = false;
    final pending = _pending;
    if (pending != null && !pending.isCompleted) {
      pending.completeError(SessionFailure(message, uncertain: true));
    }
  }

  Future<T> _exclusive<T>(Future<T> Function() action) async {
    if (_busy) {
      throw const SessionFailure('Wait for the current command to finish.');
    }
    if (!usable) {
      throw const SessionFailure('The session is closed. Reconnect.');
    }
    _busy = true;
    try {
      return await action();
    } finally {
      _busy = false;
    }
  }

  Future<DeviceResponse> _exchange(
    Operation operation, [
    List<int> payload = const [],
  ]) async {
    if (!usable) {
      throw const SessionFailure('Session closed. Inspect the host screen.');
    }
    final id = _nextId++;
    final frame = encodeCommand(operation, id, payload);
    final pending = Completer<DeviceResponse>();
    _pending = pending;
    _pendingId = id;
    _pendingOperation = operation;
    var writeConfirmed = false;
    var replyReceived = false;
    try {
      // Attach error handlers before write: an immediate disconnect/notification
      // must not become an unhandled Future error. Timeout covers BOTH operations.
      final responses = await Future.wait<DeviceResponse?>([
        pending.future.then((response) {
          replyReceived = true;
          return response;
        }),
        Future<void>.sync(() => transport.write(frame))
            .then<DeviceResponse?>((_) {
              writeConfirmed = true;
              return null;
            }),
      ], eagerError: true).timeout(timeout);
      final response = responses.first!;
      final expected = switch (operation) {
        Operation.text => payload.length,
        Operation.key => 1,
        Operation.chord => 1,
        _ => 0,
      };
      if (response.completed > expected ||
          (response.result == ResultCode.ok &&
              response.completed != expected)) {
        throw const SessionFailure(
          'Invalid execution acknowledgement.',
          uncertain: true,
        );
      }
      lastStatus = response;
      if (response.result != ResultCode.ok) throw DeviceRejected(response);
      return response;
    } on DeviceRejected {
      rethrow;
    } catch (error) {
      invalidate('The command outcome is uncertain. Inspect the host screen.');
      // A late underlying write may still finish; disconnect and prohibit any
      // further commands/chunks. Do not retry on this or a new connection.
      unawaited(transport.close().catchError((Object _) {}));
      if (error is SessionFailure) rethrow;
      final cause = error is TimeoutException
          ? 'timed out${error.duration == null ? '' : ' after ${error.duration!.inMilliseconds} ms'}'
          : 'failed: $error';
      throw SessionFailure(
        'BLE ${operation.name} request #$id $cause. '
        'GATT write: ${writeConfirmed ? 'confirmed' : 'not confirmed'}; '
        'board reply: ${replyReceived ? 'received' : 'not received'}. '
        '${operation == Operation.status ? 'Reconnect manually.' : 'Inspect the host screen and reconnect. Do not retry automatically.'}',
        uncertain: operation != Operation.status,
      );
    } finally {
      _pending = null;
      _pendingId = null;
      _pendingOperation = null;
    }
  }

  Future<DeviceResponse> status() =>
      _exclusive(() => _exchange(Operation.status));
  Future<DeviceResponse> key(HostKey key) =>
      _exclusive(() => _exchange(Operation.key, [key.usage]));
  Future<DeviceResponse> release() =>
      _exclusive(() => _exchange(Operation.release));
  Future<DeviceResponse> setControl(bool enabled) =>
      _exclusive(() => _exchange(Operation.control, [enabled ? 1 : 0]));
  Future<DeviceResponse> shortcut(KeyShortcut shortcut) => _exclusive(
    () => _exchange(Operation.chord, [shortcut.modifiers, shortcut.usage]),
  );

  Future<int> typeText(String text) {
    final chunks = splitText(
      text,
    ); // Validate the entire text before any output.
    return _exclusive(() async {
      if (_nextId + chunks.length - 1 > 65535) {
        throw const SessionFailure(
          'Session identifiers exhausted. Reconnect before sending more commands.',
        );
      }
      var completed = 0;
      for (final chunk in chunks) {
        try {
          completed += (await _exchange(Operation.text, chunk)).completed;
        } on SessionFailure catch (error) {
          throw error.withPrevious(completed);
        }
      }
      return completed;
    });
  }

  Future<void> close() async {
    invalidate('The session ended. Inspect the host screen.');
    await _notifications.cancel();
    await _disconnections.cancel();
    await transport.close();
  }
}
