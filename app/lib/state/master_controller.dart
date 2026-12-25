import 'dart:async';

import 'package:flutter/foundation.dart';

import '../ble/ble_adapter.dart';
import '../agent/agent_bridge.dart';
import '../agent/background_host.dart';
import '../protocol/device_session.dart';
import '../protocol/protocol.dart';
import '../protocol/shortcut.dart';
import '../settings/setup_settings.dart';

enum OutcomeState { sentUnverified, verified, notObserved, interrupted }

class ActionOutcome {
  const ActionOutcome({
    required this.label,
    required this.host,
    required this.completed,
    required this.state,
    this.uncertain = false,
  });
  final String label;
  final String host;
  final int completed;
  final OutcomeState state;
  final bool uncertain;

  ActionOutcome verified(bool observed) => ActionOutcome(
    label: label,
    host: host,
    completed: completed,
    state: observed ? OutcomeState.verified : OutcomeState.notObserved,
  );
}

class ActivityEntry {
  ActivityEntry(this.message) : time = DateTime.now();
  final DateTime time;
  final String message;
}

class MasterController extends ChangeNotifier {
  MasterController(
    this.adapter, {
    this.pollInterval = const Duration(seconds: 2),
    this.scanDuration = const Duration(seconds: 10),
    BackgroundHost? backgroundHost,
    bool allowLoopbackRelayForTests = false,
    this.settingsStore,
    SetupSettings? setup,
  }) {
    final saved = setup ?? SetupSettings();
    hostName = saved.hostName;
    hostProfile = saved.hostProfile;
    terminalShortcut = saved.terminalShortcut;
    relayUrl = saved.serverUrl;
    relayKey = saved.bridgeKey;
    agent = AgentBridge(
      background: backgroundHost ?? NativeBackgroundHost(),
      allowLoopbackHttp: allowLoopbackRelayForTests,
      deviceStatus: agentStatus,
      execute: _executeAgent,
      disconnectDevice: () => disconnect(stopAgent: false),
      onChanged: _notify,
    );
    _discoveries = adapter.discoveries.listen(
      (device) {
        if (!scanning) return;
        devices[device.id] = device;
        _notify();
      },
      onError: (Object error) {
        message = _describe(error);
        unawaited(stopScan());
      },
    );
  }

  final BleAdapter adapter;
  final SettingsStore? settingsStore;
  Timer? _saveTimer;
  Future<void> _saving = Future.value();
  String relayUrl = '';
  String relayKey = '';
  String hostProfile = 'custom';
  late final AgentBridge agent;
  bool agentConsent = false;
  String terminalShortcut = 'SUPER+ENTER';
  Future<void>? _refreshInFlight;
  final Duration pollInterval;
  final Duration scanDuration;
  final Map<String, NearbyDevice> devices = {};
  final List<ActivityEntry> activity = [];
  late final StreamSubscription _discoveries;
  StreamSubscription? _disconnection;
  DeviceSession? _session;
  Timer? _scanTimer;
  Timer? _pollTimer;
  int _generation = 0;
  bool _disposed = false;
  bool scanning = false;
  bool busy = false;
  bool connecting = false;
  bool prepared = false;
  String hostName = 'My computer';
  String? message;
  NearbyDevice? device;
  DeviceResponse? status;
  ActionOutcome? outcome;

  bool get connected => _session?.usable == true;
  bool get awaitingVerification =>
      outcome?.state == OutcomeState.sentUnverified;
  bool get needsInspection => outcome?.state == OutcomeState.interrupted;
  String? get sendBlockedReason {
    if (agent.active || agent.starting) {
      return 'Stop the Grok bridge before sending manual commands.';
    }
    if (connecting) return 'Wait for the connection and protocol check.';
    if (!connected) return 'Connect to SyntKey in the Connection tab.';
    if (busy) return 'Wait for the current command to finish.';
    if (awaitingVerification) {
      return 'Check the previous result on the host and confirm it above.';
    }
    if (needsInspection) {
      return 'Inspect the host and acknowledge the interrupted command above.';
    }
    if (status == null) return 'Waiting for the board status.';
    if (!status!.usbReady) {
      return 'Host USB is unavailable. Check the cable and wake the host.';
    }
    if (!prepared) {
      return 'Prepare the host, then check "The host is ready" above.';
    }
    if (!status!.armed) {
      return 'Select Enable control above. No button press on XIAO is needed.';
    }
    return null;
  }

  bool get canSend => sendBlockedReason == null;
  bool get canEnableControl =>
      !agent.active &&
      !agent.starting &&
      connected &&
      !connecting &&
      !busy &&
      prepared &&
      status?.usbReady == true &&
      status?.armed == false &&
      !awaitingVerification &&
      !needsInspection;

  Future<void> setControl(bool enabled) async {
    final session = _session;
    if (session == null ||
        !session.usable ||
        busy ||
        connecting ||
        (enabled && !canEnableControl)) {
      return;
    }
    if (session.busy) {
      message = 'A status check is in progress. Try again when it finishes.';
      _notify();
      return;
    }
    final generation = _generation;
    busy = true;
    message = null;
    _notify();
    try {
      final response = await session.setControl(enabled);
      if (generation == _generation && !_disposed && session.usable) {
        _updateStatus(response);
        if (response.armed != enabled) {
          prepared = false;
          message = 'The board did not confirm the requested control state. Check USB and reconnect.';
          _log(message!);
        }
      }
    } catch (error) {
      if (generation == _generation && !_disposed) {
        status = session.usable ? session.lastStatus : null;
        prepared = false;
        message = _describe(error);
        _log(message!);
      }
    } finally {
      busy = false;
      _notify();
    }
  }

  void _updateStatus(DeviceResponse response) {
    final previous = status;
    if (previous?.usbReady != response.usbReady ||
        previous?.armed != response.armed) {
      _log(
        'Board status: Host USB ${response.usbReady ? 'ready' : 'unavailable'}, '
        'Control ${response.armed ? 'enabled' : 'disabled'}.',
      );
    }
    status = response;
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  void _log(String text) {
    activity.insert(0, ActivityEntry(text));
    if (activity.length > 100) activity.removeLast();
  }

  static String _describe(Object error) => switch (error) {
    SessionFailure() => error.message,
    FormatException() => error.message,
    StateError() => error.message.toString(),
    _ => 'Bluetooth error: $error',
  };

  void setHostName(String value) {
    if (busy ||
        connecting ||
        awaitingVerification ||
        needsInspection ||
        agent.active ||
        agent.starting) {
      return;
    }
    hostName = value;
    prepared = false;
    agentConsent = false;
    _scheduleSave();
    _notify();
  }

  void _scheduleSave() {
    _saveTimer?.cancel();
    _saveTimer = Timer(
      const Duration(milliseconds: 400),
      () => unawaited(saveSetup()),
    );
  }

  Future<void> saveSetup() {
    _saveTimer?.cancel();
    final snapshot = SetupSettings(
      hostName: hostName,
      hostProfile: hostProfile,
      terminalShortcut: terminalShortcut,
      serverUrl: relayUrl,
      bridgeKey: relayKey,
    );
    _saving = _saving.then((_) async {
      try {
        await settingsStore?.write(snapshot);
      } catch (_) {
        message = 'Setup could not be saved. Check storage and link the app again if needed.';
        _notify();
      }
    });
    return _saving;
  }

  void setHostProfile(String value) {
    if (busy ||
        connecting ||
        agent.active ||
        agent.starting ||
        awaitingVerification ||
        needsInspection) {
      return;
    }
    if (!['windows', 'linux', 'custom'].contains(value)) return;
    hostProfile = value;
    if (value == 'windows') {
      hostName = 'Windows computer';
      terminalShortcut = 'SUPER+R';
    }
    if (value == 'linux') {
      hostName = 'Linux computer';
      terminalShortcut = 'SUPER+ENTER';
    }
    prepared = false;
    agentConsent = false;
    _scheduleSave();
    _notify();
  }

  void setTerminalShortcut(String value) {
    if (agent.active || agent.starting || busy) return;
    terminalShortcut = value;
    agentConsent = false;
    _scheduleSave();
    _notify();
  }

  Future<void> rememberRelay(String url, String key) async {
    if (agent.active || agent.starting) return;
    relayUrl = url.trim();
    relayKey = key.trim();
    agentConsent = false;
    await saveSetup();
    _notify();
  }

  void setPrepared(bool value) {
    if (busy ||
        awaitingVerification ||
        needsInspection ||
        agent.active ||
        agent.starting) {
      return;
    }
    prepared = value && hostName.trim().isNotEmpty;
    _notify();
  }

  Future<void> scan() async {
    if (busy || connecting || connected || scanning) return;
    final generation = ++_generation;
    scanning = true;
    devices.clear();
    message = null;
    _notify();
    try {
      await adapter.requestAccess();
      if (_disposed || generation != _generation) return;
      await adapter.startScan();
      if (_disposed || generation != _generation) {
        await adapter.stopScan();
        return;
      }
      _log('Scanning for SyntKey over BLE.');
      _scanTimer = Timer(scanDuration, () => unawaited(stopScan()));
    } catch (error) {
      if (generation == _generation && !_disposed) {
        scanning = false;
        message = _describe(error);
        _log(message!);
      }
    }
    _notify();
  }

  Future<void> stopScan() async {
    _scanTimer?.cancel();
    if (!scanning) return;
    scanning = false;
    ++_generation;
    try {
      await adapter.stopScan();
    } catch (error) {
      message = _describe(error);
    }
    _notify();
  }

  Future<void> connect(NearbyDevice target) async {
    if (busy || connecting || connected) return;
    await stopScan();
    if (_session != null) await disconnect();
    final generation = ++_generation;
    connecting = true;
    prepared = false;
    status = null;
    message = null;
    _notify();
    DeviceSession? candidate;
    try {
      final transport = await adapter.connect(target.id);
      candidate = DeviceSession(transport);
      if (_disposed || generation != _generation) {
        await candidate.close();
        return;
      }
      _session = candidate;
      device = target;
      _disconnection = transport.disconnected.listen((_) {
        if (generation == _generation && !_disposed) {
          status = null;
          prepared = false;
          message = 'BLE disconnected. Reconnect manually.';
          _log(message!);
          _pollTimer?.cancel();
          if (agent.active || agent.starting) {
            unawaited(agent.stop(reason: message));
          }
          _notify();
        }
      });
      final state = await candidate.status();
      if (_disposed || generation != _generation) return;
      _updateStatus(state);
      _log('Connected to ${target.name}. Protocol v3 confirmed.');
      _pollTimer = Timer.periodic(
        pollInterval,
        (_) => unawaited(refreshStatus()),
      );
    } catch (error) {
      if (generation == _generation && !_disposed) {
        message = _describe(error);
        _log(message!);
        _session = null;
        device = null;
        await _disconnection?.cancel();
      }
      try {
        await candidate?.close();
      } catch (_) {}
    } finally {
      connecting = false;
      _notify();
    }
  }

  Future<void> refreshStatus() async {
    final existing = _refreshInFlight;
    if (existing != null) return existing;
    final refresh = _refreshStatus();
    _refreshInFlight = refresh;
    try {
      await refresh;
    } finally {
      if (identical(_refreshInFlight, refresh)) _refreshInFlight = null;
    }
  }

  Future<void> _refreshStatus() async {
    final session = _session;
    if (session == null ||
        !session.usable ||
        session.busy ||
        busy ||
        connecting) {
      return;
    }
    final generation = _generation;
    try {
      final response = await session.status();
      if (generation == _generation && !_disposed && session.usable) {
        _updateStatus(response);
      }
    } catch (error) {
      if (generation == _generation && !_disposed) {
        status = null;
        prepared = false;
        message = _describe(error);
        _log(message!);
      }
    }
    _notify();
  }

  Future<void> sendText(String text) async {
    try {
      splitText(text);
    } on FormatException catch (error) {
      message = error.message;
      _notify();
      return;
    }
    await _send(
      text == helloText ? 'Hello Traveler' : 'Text (${text.length} characters)',
      (session) => session.typeText(text),
    );
  }

  Future<void> sendKey(HostKey key) => _send(
    'Key ${key.label}',
    (session) async => (await session.key(key)).completed,
  );

  Future<void> sendShortcut(KeyShortcut shortcut) => _send(
    'Shortcut ${shortcut.label}',
    (session) async => (await session.shortcut(shortcut)).completed,
  );

  Map<String, dynamic> agentStatus() => {
    'host_name': hostName,
    'host_name_source': 'operator',
    'ble_connected': connected,
    'usb_ready': status?.usbReady == true,
    'control_enabled': status?.armed == true,
    'terminal_shortcut': terminalShortcut,
    'host_profile': hostProfile,
    'protocol_version': protocolVersion,
    'operator_prepared': prepared,
    'needs_inspection': needsInspection,
  };

  void setAgentConsent(bool value) {
    if (agent.active || agent.starting) return;
    agentConsent = value;
    _notify();
  }

  Future<void> startAgent(String url, String key) async {
    if (!connected ||
        status?.usbReady != true ||
        busy ||
        connecting ||
        awaitingVerification ||
        needsInspection ||
        !agentConsent) {
      message = 'Connect the board, inspect any previous result, and authorize Grok in the Grok tab.';
      _notify();
      return;
    }
    try {
      KeyShortcut.parse(terminalShortcut);
      if (hostName.trim().isEmpty) {
        throw const FormatException('Enter the host name.');
      }
      prepared = true;
      relayUrl = url.trim();
      relayKey = key.trim();
      await agent.start(url, key);
      if (agent.active) {
        await saveSetup();
        _log(
          'Grok bridge started. The operator authorized this host for up to 30 minutes.',
        );
      }
    } catch (error) {
      message = 'Cannot start the Grok bridge: $error';
      _log(message!);
    }
    _notify();
  }

  Future<Map<String, dynamic>> _executeAgent(
    String action,
    Map<String, dynamic> args,
    Duration validity,
  ) async {
    Map<String, dynamic> rejected(String text, {bool stop = false}) => {
      'status': 'operator_required',
      'message': text,
      'screen_verified': false,
      'stop_bridge': stop,
    };
    final session = _session;
    final generation = _generation;
    if (!agent.active || session == null || !session.usable || busy) {
      return rejected(
        'Bridge unavailable or busy. Ask the operator to check SyntKey.',
      );
    }
    final disabling = action == 'control' && args['enabled'] == false;
    if (!disabling && (!prepared || needsInspection)) {
      return rejected(
        'Operator inspection or preparation is required.',
        stop: true,
      );
    }
    busy = true;
    _notify();
    Timer? deadline;
    final elapsed = Stopwatch()..start();
    try {
      await _refreshInFlight;
      if (!agent.active ||
          generation != _generation ||
          !session.usable ||
          !identical(session, _session)) {
        return rejected('The bridge session ended. Nothing new was sent.');
      }
      if (!disabling && status?.usbReady != true) {
        return rejected(
          'Host USB is unavailable. Ask the operator to check it.',
          stop: true,
        );
      }
      if (action != 'control' && status?.armed != true) {
        return rejected(
          'Control is disabled. Call set_control(enabled=true) within the operator-authorized session.',
        );
      }
      final remaining = validity - elapsed.elapsed;
      if (remaining <= Duration.zero) {
        return rejected(
          'The action expired before execution. Nothing was sent.',
        );
      }
      deadline = Timer(remaining, () {
        session.invalidate(
          'The remote action deadline expired. Inspect the host.',
        );
        unawaited(session.close());
      });
      int completed;
      String label;
      switch (action) {
        case 'control':
          if (args['enabled'] is! bool) {
            throw const FormatException('Invalid control action.');
          }
          final enabled = args['enabled'] as bool;
          final response = await session.setControl(enabled);
          _updateStatus(response);
          if (response.armed != enabled) {
            return rejected(
              'The board did not confirm the requested control state.',
              stop: true,
            );
          }
          return {
            'status': 'control_updated',
            'control_enabled': response.armed,
            'usb_ready': response.usbReady,
            'screen_verified': false,
          };
        case 'text':
          if (args['text'] is! String) {
            throw const FormatException('Missing text.');
          }
          completed = await session.typeText(args['text'] as String);
          label = 'Grok text (${(args['text'] as String).length} characters)';
        case 'key':
          final key = HostKey.values.where(
            (key) =>
                key.label.toUpperCase() == args['key'] ||
                key.name.toUpperCase() == args['key'],
          );
          if (key.isEmpty) throw const FormatException('Unsupported key.');
          completed = (await session.key(key.first)).completed;
          label = 'Grok key ${args['key']}';
        case 'open_terminal':
          final shortcut = KeyShortcut.parse(terminalShortcut);
          completed = (await session.shortcut(shortcut)).completed;
          if (hostProfile == 'windows') {
            // Windows Run dialog readiness is not observable through HID.
            await Future<void>.delayed(const Duration(milliseconds: 700));
            if (!agent.active || generation != _generation || !session.usable) {
              throw SessionFailure(
                'Terminal opening was interrupted. Inspect the host.',
                completed: completed,
                uncertain: true,
              );
            }
            try {
              completed += await session.typeText('cmd');
              completed += (await session.key(HostKey.enter)).completed;
            } on SessionFailure catch (error) {
              throw error.withPrevious(completed);
            }
          }
          label = 'Grok open terminal (${shortcut.label})';
        case 'shortcut':
          final modifiers = args['modifiers'];
          if (modifiers is! List ||
              modifiers.any((m) => m is! String) ||
              args['key'] is! String) {
            throw const FormatException('Invalid shortcut.');
          }
          final shortcut = KeyShortcut.parse(
            [...modifiers, args['key']].join('+'),
          );
          completed = (await session.shortcut(shortcut)).completed;
          label = 'Grok shortcut ${shortcut.label}';
        default:
          throw const FormatException('Unsupported remote action.');
      }
      if (generation == _generation &&
          identical(session, _session) &&
          session.usable) {
        status = session.lastStatus;
      }
      outcome = ActionOutcome(
        label: label,
        host: hostName,
        completed: completed,
        state: OutcomeState.sentUnverified,
      );
      _log(
        '$label: $completed confirmed input cycles. Screen result unverified.',
      );
      return {
        'status': 'sent_unverified',
        'completed': completed,
        'screen_verified': false,
        'message': 'USB input acknowledged. This does not confirm screen content. Ask the operator when visual feedback is needed.',
      };
    } on FormatException catch (error) {
      return rejected(error.message);
    } catch (error) {
      final failure = error is SessionFailure
          ? error
          : SessionFailure(_describe(error), uncertain: true);
      prepared = false;
      outcome = ActionOutcome(
        label: 'Grok $action',
        host: hostName,
        completed: failure.completed,
        state: OutcomeState.interrupted,
        uncertain: failure.uncertain,
      );
      message = failure.message;
      _log('Grok action interrupted: ${failure.message}');
      return {
        ...rejected(failure.message, stop: true),
        'completed': failure.completed,
        'outcome_uncertain': failure.uncertain,
      };
    } finally {
      deadline?.cancel();
      busy = false;
      _notify();
    }
  }

  Future<void> _send(
    String label,
    Future<int> Function(DeviceSession) action,
  ) async {
    if (!canSend) {
      message = sendBlockedReason;
      _notify();
      return;
    }
    final session = _session!;
    if (session.busy) {
      message = 'A status check is in progress. Try again when it finishes.';
      _notify();
      return;
    }
    final host = hostName.trim();
    busy = true;
    message = null;
    outcome = null;
    _notify();
    try {
      final completed = await action(session);
      outcome = ActionOutcome(
        label: label,
        host: host,
        completed: completed,
        state: OutcomeState.sentUnverified,
      );
      status = identical(session, _session) && session.usable
          ? session.lastStatus
          : null;
      _log(
        '$label: sent $completed. Waiting for the operator to inspect the screen.',
      );
    } catch (error) {
      final failure = error is SessionFailure
          ? error
          : SessionFailure(_describe(error), uncertain: true);
      outcome = ActionOutcome(
        label: label,
        host: host,
        completed: failure.completed,
        state: OutcomeState.interrupted,
        uncertain: failure.uncertain,
      );
      message = failure.message;
      prepared = false;
      status = session.usable ? session.lastStatus : null;
      _log('$label: interrupted. Confirmed cycles: ${failure.completed}.');
    } finally {
      busy = false;
      _notify();
    }
  }

  void verify(bool observed) {
    if (!awaitingVerification) return;
    outcome = outcome!.verified(observed);
    if (!observed) prepared = false;
    if (!observed && agent.active) {
      unawaited(
        agent.stop(
          reason: 'The operator did not confirm the result. Inspect the host.',
        ),
      );
    }
    _log(
      observed
          ? 'The operator confirmed the result on the host.'
          : 'The operator did not confirm the result. Prepare the host again.',
    );
    _notify();
  }

  void acknowledgeInspection() {
    if (!needsInspection) return;
    outcome = null;
    prepared = false;
    message = null;
    _log(
      'The operator inspected the screen after interruption. The task was not retried.',
    );
    _notify();
  }

  Future<void> releaseKeys() async {
    final session = _session;
    if (session == null || !session.usable || session.busy || busy) return;
    busy = true;
    try {
      await session.release();
      _log('Sent key release.');
    } catch (error) {
      message = _describe(error);
    }
    busy = false;
    _notify();
  }

  Future<void> disconnect({
    bool background = false,
    bool stopAgent = true,
  }) async {
    if (stopAgent && (agent.active || agent.starting)) {
      await agent.stop(reason: 'Bridge stopped and BLE disconnected.');
      return;
    }
    ++_generation;
    _scanTimer?.cancel();
    _pollTimer?.cancel();
    final wasScanning = scanning;
    scanning = false;
    prepared = false;
    agentConsent = false;
    status = null;
    final session = _session;
    _session = null;
    device = null;
    await _disconnection?.cancel();
    _disconnection = null;
    if (wasScanning) {
      try {
        await adapter.stopScan();
      } catch (_) {}
    }
    try {
      await session?.close();
    } catch (error) {
      message = _describe(error);
    }
    if (session != null) {
      message = background
          ? 'The app entered the background. Disconnected; the task will not resume automatically.'
          : 'Disconnected.';
      _log(message!);
    }
    _notify();
  }

  void clearActivity() {
    activity.clear();
    _notify();
  }

  @override
  void dispose() {
    _saveTimer?.cancel();
    _disposed = true;
    unawaited(disconnect());
    unawaited(_discoveries.cancel());
    unawaited(adapter.dispose());
    super.dispose();
  }
}
