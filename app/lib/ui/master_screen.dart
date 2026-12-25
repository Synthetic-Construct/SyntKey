import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../protocol/protocol.dart';
import '../state/master_controller.dart';
import '../agent/pairing_client.dart';
import '../settings/setup_links.dart';

class MasterScreen extends StatefulWidget {
  const MasterScreen({super.key, required this.controller});
  final MasterController controller;

  @override
  State<MasterScreen> createState() => _MasterScreenState();
}

class _MasterScreenState extends State<MasterScreen> {
  late final TextEditingController _host;
  final _text = TextEditingController();
  final _serverUrl = TextEditingController();
  final _bridgeKey = TextEditingController();
  final _terminalShortcut = TextEditingController(text: 'SUPER+ENTER');
  final _pairingCode = TextEditingController();
  bool _linking = false;
  StreamSubscription<String>? _setupLinks;
  String? _bridgeImportError;
  final _scroll = ScrollController();
  ActionOutcome? _previousOutcome;
  int _tab = 0;
  MasterController get c => widget.controller;

  @override
  void initState() {
    super.initState();
    _host = TextEditingController(text: c.hostName);
    _terminalShortcut.text = c.terminalShortcut;
    _serverUrl.text = c.relayUrl.isEmpty
        ? PairingClient.hostedOrigin
        : c.relayUrl;
    _bridgeKey.text = c.relayKey;
    c.addListener(_showOutcome);
    _setupLinks = SetupLinks.links.listen(_receiveSetupLink);
    unawaited(
      SetupLinks.initialize()
          .then((value) {
            if (value != null && mounted) _receiveSetupLink(value);
          })
          .catchError((Object _) {
            /* Manual setup remains available. */
          }),
    );
  }

  void _receiveSetupLink(String value) {
    if (!mounted || c.agent.active || c.agent.starting || _linking) return;
    try {
      final parsed = SetupLinks.parse(value);
      c.setAgentConsent(false);
      setState(() {
        _serverUrl.text = parsed['server']!;
        _bridgeKey.clear();
        _pairingCode.text = parsed['code']!;
        _tab = 2;
        _bridgeImportError =
            'Check the service address, then select Link this app.';
      });
    } catch (error) {
      setState(() => _bridgeImportError = error.toString());
    }
  }

  void _showOutcome() {
    if (identical(c.outcome, _previousOutcome)) return;
    _previousOutcome = c.outcome;
    if (c.outcome == null || _tab != 1) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && _scroll.hasClients) _scroll.jumpTo(0);
    });
  }

  @override
  void dispose() {
    unawaited(_setupLinks?.cancel());
    c.removeListener(_showOutcome);
    _scroll.dispose();
    _host.dispose();
    _text.dispose();
    _serverUrl.dispose();
    _bridgeKey.dispose();
    _terminalShortcut.dispose();
    _pairingCode.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: c,
    builder: (context, _) => Scaffold(
      appBar: AppBar(
        title: const Row(
          children: [
            Icon(Icons.keyboard_alt_outlined),
            SizedBox(width: 10),
            Flexible(
              child: Text(
                'SyntKey',
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontWeight: FontWeight.w700),
              ),
            ),
            SizedBox(width: 10),
            Text(
              'MASTER',
              style: TextStyle(
                fontSize: 11,
                letterSpacing: 2,
                color: Color(0xff006d65),
              ),
            ),
          ],
        ),
        actions: [
          if (c.connected || c.connecting || c.busy)
            TextButton.icon(
              onPressed: c.disconnect,
              icon: const Icon(Icons.link_off),
              label: const Text('Disconnect'),
            ),
        ],
      ),
      body: SafeArea(
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 820),
            child: ListView(
              controller: _scroll,
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
              children: [
                _route(),
                if (c.message != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: _notice(c.message!, Icons.info_outline),
                  ),
                const SizedBox(height: 16),
                ...switch (_tab) {
                  0 => _connection(),
                  1 => _control(),
                  2 => _grok(),
                  _ => _diagnostics(),
                },
              ],
            ),
          ),
        ),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _tab,
        onDestinationSelected: (index) => setState(() => _tab = index),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.bluetooth),
            label: 'Connection',
          ),
          NavigationDestination(
            icon: Icon(Icons.keyboard_outlined),
            label: 'Control',
          ),
          NavigationDestination(icon: Icon(Icons.hub_outlined), label: 'Grok'),
          NavigationDestination(
            icon: Icon(Icons.receipt_long_outlined),
            label: 'Diagnostics',
          ),
        ],
      ),
    ),
  );

  Widget _route() => Container(
    padding: const EdgeInsets.all(16),
    decoration: BoxDecoration(
      color: const Color(0xff123c3b),
      borderRadius: BorderRadius.circular(16),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          'CONTROL DIRECTION',
          style: TextStyle(
            color: Color(0xff9fceca),
            fontSize: 10,
            letterSpacing: 1.8,
          ),
        ),
        const SizedBox(height: 8),
        DefaultTextStyle.merge(
          style: const TextStyle(
            color: Colors.white,
            fontWeight: FontWeight.w600,
          ),
          child: Wrap(
            spacing: 6,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              const Text('This device'),
              const Icon(Icons.chevron_right, color: Colors.white, size: 18),
              const Text('SyntKey'),
              const Icon(Icons.chevron_right, color: Colors.white, size: 18),
              Text(c.hostName.trim().isEmpty ? 'Host' : c.hostName),
            ],
          ),
        ),
        const SizedBox(height: 5),
        const Text(
          'Master over BLE · Host over USB',
          style: TextStyle(color: Color(0xffc0d8d6), fontSize: 12),
        ),
      ],
    ),
  );

  Widget _hostSetup() => _section('Your host', [
    const Text('Choose the device connected to your SyntKey board by USB.'),
    const SizedBox(height: 12),
    DropdownButtonFormField<String>(
      isExpanded: true,
      initialValue: ['windows', 'linux', 'custom'].contains(c.hostProfile)
          ? c.hostProfile
          : 'custom',
      decoration: const InputDecoration(labelText: 'Host profile'),
      items: const [
        DropdownMenuItem(
          value: 'custom',
          child: Text('Other / custom shortcut'),
        ),
        DropdownMenuItem(
          value: 'windows',
          child: Text('Windows — Command Prompt'),
        ),
        DropdownMenuItem(
          value: 'linux',
          child: Text('Linux — terminal shortcut'),
        ),
      ],
      onChanged:
          c.agent.active ||
              c.agent.starting ||
              c.busy ||
              c.awaitingVerification ||
              c.needsInspection
          ? null
          : (value) {
              if (value == null) return;
              c.setHostProfile(value);
              _host.text = c.hostName;
              _terminalShortcut.text = c.terminalShortcut;
            },
    ),
    const SizedBox(height: 8),
    const Text(
      'Use an English (US) physical keyboard layout. Text supports printable ASCII; terminal output is not read.',
    ),
  ]);

  List<Widget> _connection() => [
    Text(
      'Connect your SyntKey',
      style: Theme.of(context).textTheme.headlineSmall
          ?.copyWith(fontWeight: FontWeight.w700),
    ),
    const SizedBox(height: 8),
    const Text(
      'Connect XIAO by USB to the device you want to control. Select the board here to connect over Bluetooth.',
    ),
    const SizedBox(height: 16),
    _section('Connection', [
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          _badge('BLE', c.connected),
          _badge('Host USB', c.status?.usbReady == true),
          _badge('Control', c.status?.armed == true),
        ],
      ),
      const SizedBox(height: 16),
      if (c.connecting)
        const Row(
          children: [
            SizedBox(
              width: 18,
              height: 18,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            SizedBox(width: 12),
            Flexible(child: Text('Connecting and checking the protocol…')),
          ],
        )
      else if (c.connected) ...[
        Text(
          c.device!.name,
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 8),
        Text(
          c.status?.usbReady == true
              ? 'USB is ready. Prepare a text field on the host and select Enable control in the Control tab.'
              : 'Check the USB connection to the host. BLE alone cannot send keyboard input.',
        ),
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: () => setState(() => _tab = 1),
          icon: const Icon(Icons.arrow_forward),
          label: const Text('Open controls'),
        ),
      ] else ...[
        FilledButton.icon(
          onPressed: c.scanning ? c.stopScan : c.scan,
          icon: Icon(c.scanning ? Icons.stop : Icons.bluetooth_searching),
          label: Text(c.scanning ? 'Stop scanning' : 'Find SyntKey'),
        ),
        if (c.scanning)
          const Padding(
            padding: EdgeInsets.only(top: 16),
            child: LinearProgressIndicator(),
          ),
        const SizedBox(height: 12),
        const Text(
          'Allow Nearby devices access. When Bluetooth asks, enter the six-digit pairing PIN shown by the firmware installer. If you reinstalled firmware, first forget the old Bluetooth pairing in system settings.',
        ),
      ],
    ]),
    if (!c.connected && !c.connecting) ...[
      const SizedBox(height: 16),
      if (c.devices.isEmpty)
        _section('Nearby devices', [
          const Icon(Icons.sensors, size: 36, color: Color(0xff74918f)),
          const SizedBox(height: 12),
          Text(
            c.scanning
                ? 'Looking for a board running SyntKey firmware…'
                : 'No device selected.',
          ),
          const SizedBox(height: 6),
          const Text(
            'If the list stays empty, check XIAO power and Bluetooth.',
          ),
        ])
      else
        ...c.devices.values.map(
          (device) => Card(
            child: ListTile(
              contentPadding: const EdgeInsets.symmetric(
                horizontal: 20,
                vertical: 10,
              ),
              leading: const Icon(Icons.developer_board),
              title: Text(device.name),
              subtitle: Text(
                '${device.id}\n${device.rssi == null ? 'Signal unavailable' : 'Signal: ${device.rssi} dBm'}',
              ),
              isThreeLine: true,
              trailing: const Icon(Icons.chevron_right),
              onTap: () => c.connect(device),
            ),
          ),
        ),
    ],
  ];

  List<Widget> _control() => [
    Text(
      'Host controls',
      style: Theme.of(context).textTheme.headlineSmall
          ?.copyWith(fontWeight: FontWeight.w700),
    ),
    const SizedBox(height: 8),
    const Text(
      'Text is sent to the focused field on the device connected to XIAO by USB.',
    ),
    const SizedBox(height: 16),
    if (c.outcome != null) ...[_outcome(), const SizedBox(height: 12)],
    _section('1. Prepare the host', [
      TextField(
        controller: _host,
        onChanged: c.setHostName,
        enabled:
            !c.agent.active &&
            !c.agent.starting &&
            !c.busy &&
            !c.connecting &&
            !c.awaitingVerification &&
            !c.needsInspection,
        decoration: const InputDecoration(
          labelText: 'Host name',
          helperMaxLines: 3,
          helperText: 'Provided by the operator, not detected automatically.',
        ),
      ),
      const SizedBox(height: 12),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        value: c.prepared,
        onChanged:
            c.busy ||
                c.awaitingVerification ||
                c.needsInspection ||
                c.agent.active ||
                c.agent.starting
            ? null
            : (value) => c.setPrepared(value ?? false),
        title: const Text('The host is ready'),
        subtitle: const Text(
          'I confirm the host name, unlocked screen, focused text field, English (US) layout and Caps Lock off.',
        ),
      ),
    ]),
    const SizedBox(height: 12),
    _section('2. Enable control', [
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          _badge('BLE', c.connected),
          _badge('Host USB', c.status?.usbReady == true),
          _badge('Control', c.status?.armed == true),
        ],
      ),
      const SizedBox(height: 12),
      const Text(
        'Enable control here after preparing the host. Control stays enabled for 120 seconds. No button press on XIAO is needed.',
      ),
      const SizedBox(height: 12),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          FilledButton.icon(
            key: const Key('enable-control-button'),
            onPressed: c.canEnableControl ? () => c.setControl(true) : null,
            icon: const Icon(Icons.play_arrow),
            label: const Text('Enable control'),
          ),
          OutlinedButton.icon(
            onPressed: c.connected && !c.busy && c.status?.armed == true
                ? () => c.setControl(false)
                : null,
            icon: const Icon(Icons.stop),
            label: const Text('Disable control'),
          ),
        ],
      ),
    ]),
    const SizedBox(height: 12),
    _section('3. Send a command', [
      if (c.sendBlockedReason != null) ...[
        Text(c.sendBlockedReason!, key: const Key('send-blocked-reason')),
        const SizedBox(height: 12),
      ],
      FilledButton.icon(
        key: const Key('hello-button'),
        onPressed: c.canSend ? () => c.sendText(helloText) : null,
        icon: const Icon(Icons.waving_hand_outlined),
        label: const Text('Test: Hello Traveler'),
      ),
      const SizedBox(height: 20),
      TextField(
        controller: _text,
        minLines: 2,
        maxLines: 5,
        maxLength: 1024,
        enabled: !c.busy && !c.awaitingVerification && !c.needsInspection,
        decoration: const InputDecoration(
          labelText: 'Custom text',
          helperMaxLines: 3,
          hintText: 'Enter a message for the host',
          helperText: 'Printable ASCII only, without accents or newlines. Send Enter separately.',
        ),
      ),
      const SizedBox(height: 8),
      FilledButton.tonalIcon(
        onPressed: c.canSend ? () => c.sendText(_text.text) : null,
        icon: const Icon(Icons.send_outlined),
        label: const Text('Send text'),
      ),
      const SizedBox(height: 20),
      const Text('Single key', style: TextStyle(fontWeight: FontWeight.w600)),
      const SizedBox(height: 8),
      Wrap(
        spacing: 8,
        runSpacing: 4,
        children: [
          for (final key in HostKey.values)
            OutlinedButton(
              onPressed: c.canSend ? () => c.sendKey(key) : null,
              child: Text(key.label),
            ),
        ],
      ),
      if (c.busy)
        const Padding(
          padding: EdgeInsets.only(top: 16),
          child: LinearProgressIndicator(),
        ),
    ]),
  ];

  Widget _outcome() {
    final outcome = c.outcome!;
    final title = switch (outcome.state) {
      OutcomeState.sentUnverified => 'Check the result on the host',
      OutcomeState.verified => 'Confirmed by the operator',
      OutcomeState.notObserved => 'Result not confirmed',
      OutcomeState.interrupted => 'Operator assistance required',
    };
    return _section(title, [
      Text(
        '${outcome.label} · ${outcome.host}',
        style: const TextStyle(fontWeight: FontWeight.w600),
      ),
      const SizedBox(height: 8),
      Text(
        'Confirmed key cycles: ${outcome.completed}. This does not verify the screen content.',
      ),
      if (c.awaitingVerification) ...[
        const SizedBox(height: 12),
        Text(
          outcome.label == helloText
              ? 'Does the screen show exactly "Hello Traveler"?'
              : 'Does the result on the screen match the command?',
        ),
        const SizedBox(height: 12),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            FilledButton(
              onPressed: () => c.verify(true),
              child: const Text('Yes, confirmed'),
            ),
            OutlinedButton(
              onPressed: () => c.verify(false),
              child: const Text('No, it does not match'),
            ),
          ],
        ),
      ],
      if (c.needsInspection) ...[
        const SizedBox(height: 12),
        const Text(
          'Inspect the screen and prepare the field again. Interrupted commands are never retried automatically.',
        ),
        const SizedBox(height: 12),
        OutlinedButton(
          onPressed: c.acknowledgeInspection,
          child: const Text('I inspected the screen'),
        ),
      ],
    ]);
  }

  List<Widget> _diagnostics() => [
    Text(
      'Diagnostics',
      style: Theme.of(context).textTheme.headlineSmall
          ?.copyWith(fontWeight: FontWeight.w700),
    ),
    const SizedBox(height: 16),
    _section('Session status', [
      Text('Board: ${c.device?.name ?? 'disconnected'}'),
      if (c.device != null) SelectableText(c.device!.id),
      const SizedBox(height: 8),
      Text(
        'Host: ${c.hostName} · ${c.prepared ? 'confirmed by the operator' : 'awaiting confirmation'}',
      ),
      const SizedBox(height: 8),
      const Text(
        'Protocol v3 · Grok MCP → BLE → USB HID\nScreen contents are not available to the agent.',
      ),
      const SizedBox(height: 12),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          OutlinedButton.icon(
            onPressed: c.connected && !c.busy ? c.refreshStatus : null,
            icon: const Icon(Icons.refresh),
            label: const Text('Refresh status'),
          ),
          OutlinedButton.icon(
            onPressed: c.connected && !c.busy ? c.releaseKeys : null,
            icon: const Icon(Icons.keyboard_hide_outlined),
            label: const Text('Release keys'),
          ),
        ],
      ),
      const SizedBox(height: 12),
      const Text(
        'The authorized Grok bridge keeps BLE active in the background. Outside bridge mode, leaving the app disconnects BLE. Commands are never replayed.',
      ),
    ]),
    const SizedBox(height: 12),
    _section('Recent activity', [
      if (c.activity.isEmpty)
        const Text('Activity will appear when you start using the app.'),
      for (final entry in c.activity)
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Text('${_time(entry.time)}  ${entry.message}'),
        ),
      if (c.activity.isNotEmpty)
        TextButton(
          onPressed: c.clearActivity,
          child: const Text('Clear activity'),
        ),
    ]),
    TextButton(
      onPressed: () => showLicensePage(
        context: context,
        applicationName: 'SyntKey Master',
        applicationVersion: '0.4.0',
      ),
      child: const Text('Open-source licenses'),
    ),
  ];

  List<Widget> _grok() {
    final running = c.agent.active || c.agent.starting;
    return [
      Text(
        'Grok bridge',
        style: Theme.of(context).textTheme.headlineSmall
            ?.copyWith(fontWeight: FontWeight.w700),
      ),
      const SizedBox(height: 8),
      const Text(
        'Write your task in the Grok app. This bridge receives its tool calls and sends keyboard actions to your USB host.',
      ),
      const SizedBox(height: 16),
      _hostSetup(),
      const SizedBox(height: 12),
      if (c.agent.message != null) ...[
        _notice(c.agent.message!, Icons.info_outline),
        const SizedBox(height: 12),
      ],
      if (_bridgeImportError != null) ...[
        _notice(_bridgeImportError!, Icons.error_outline),
        const SizedBox(height: 12),
      ],
      _section('1. Link your account', [
        TextField(
          controller: _serverUrl,
          enabled: !running && !_linking,
          autocorrect: false,
          enableSuggestions: false,
          keyboardType: TextInputType.url,
          onChanged: (_) {
            // Credentials and consent apply only to the original relay.
            _bridgeKey.clear();
            _pairingCode.clear();
            c.setAgentConsent(false);
            setState(() => _bridgeImportError = null);
          },
          decoration: const InputDecoration(
            labelText: 'HTTPS relay URL',
            hintText: 'https://your-relay.example',
            helperMaxLines: 2,
            helperText:
                'Scan your pairing QR or enter the address without /mcp.',
          ),
        ),
        const SizedBox(height: 12),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            OutlinedButton.icon(
              onPressed: running || _linking || _serverUrl.text.trim().isEmpty
                  ? null
                  : () async {
                      try {
                        await SetupLinks.openAccount(_serverUrl.text);
                      } catch (error) {
                        if (mounted) {
                          setState(() => _bridgeImportError = error.toString());
                        }
                      }
                    },
              icon: const Icon(Icons.open_in_browser),
              label: const Text('Open account'),
            ),
            OutlinedButton.icon(
              onPressed: running || _linking
                  ? null
                  : () async {
                      c.agent.importing = true;
                      try {
                        final value = await SetupLinks.scan();
                        if (value != null) _receiveSetupLink(value);
                      } catch (error) {
                        if (mounted) {
                          setState(() => _bridgeImportError = error.toString());
                        }
                      } finally {
                        c.agent.importing = false;
                      }
                    },
              icon: const Icon(Icons.qr_code_scanner),
              label: const Text('Scan pairing QR'),
            ),
          ],
        ),
        const SizedBox(height: 12),
        Text(
          _bridgeKey.text.isNotEmpty
              ? 'This app is linked. Your setup is saved on this device.'
              : 'Open your SyntKey account, create a pairing code, and enter it here. No configuration file is needed.',
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _pairingCode,
          enabled: !running && !_linking,
          textCapitalization: TextCapitalization.characters,
          autocorrect: false,
          decoration: const InputDecoration(
            labelText: 'Pairing code',
            hintText: 'ABCDE-23456',
          ),
        ),
        const SizedBox(height: 8),
        FilledButton.icon(
          onPressed: running || _linking || _serverUrl.text.trim().isEmpty
              ? null
              : () async {
                  setState(() {
                    _linking = true;
                    _bridgeImportError = null;
                  });
                  try {
                    final config = await PairingClient().claim(
                      _serverUrl.text,
                      _pairingCode.text,
                    );
                    if (!mounted) return;
                    _serverUrl.text = config['server_url'] as String;
                    _bridgeKey.text = config['bridge_key'] as String;
                    await c.rememberRelay(_serverUrl.text, _bridgeKey.text);
                    if (mounted) _pairingCode.clear();
                  } catch (error) {
                    if (mounted) {
                      _bridgeImportError = error is StateError
                          ? error.message.toString()
                          : error.toString();
                    }
                  } finally {
                    if (mounted) setState(() => _linking = false);
                  }
                },
          icon: const Icon(Icons.link),
          label: Text(_linking ? 'Linking…' : 'Link this app'),
        ),
        ExpansionTile(
          title: const Text('Advanced / self-hosted setup'),
          children: [
            OutlinedButton.icon(
              onPressed: running || _linking
                  ? null
                  : () async {
                      try {
                        final config = await c.agent.importConfig();
                        if (!mounted || config == null) return;
                        setState(() {
                          _serverUrl.text = config['server_url'] as String;
                          _bridgeKey.text = config['bridge_key'] as String;
                          _bridgeImportError = null;
                        });
                        await c.rememberRelay(_serverUrl.text, _bridgeKey.text);
                      } catch (error) {
                        if (mounted) {
                          setState(() => _bridgeImportError = error.toString());
                        }
                      }
                    },
              icon: const Icon(Icons.file_open_outlined),
              label: const Text('Import device-setup.json'),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _bridgeKey,
              enabled: !running,
              obscureText: true,
              autocorrect: false,
              enableSuggestions: false,
              decoration: const InputDecoration(
                labelText: 'Bridge key',
                helperMaxLines: 3,
                helperText: 'Keep this key private. It is separate from the Grok connector login.',
              ),
            ),
            const SizedBox(height: 12),
            OutlinedButton(
              onPressed: running
                  ? null
                  : () async {
                      await c.rememberRelay(_serverUrl.text, _bridgeKey.text);
                      if (mounted) setState(() {});
                    },
              child: const Text('Save advanced setup'),
            ),
          ],
        ),
      ]),
      const SizedBox(height: 12),
      _section('2. Authorize this host', [
        TextField(
          controller: _host,
          enabled: !running && !c.awaitingVerification && !c.needsInspection,
          onChanged: c.setHostName,
          decoration: const InputDecoration(labelText: 'Host name'),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _terminalShortcut,
          enabled: !running,
          autocorrect: false,
          onChanged: (value) {
            c.setTerminalShortcut(value);
          },
          decoration: const InputDecoration(
            labelText: 'Terminal shortcut',
            helperMaxLines: 3,
            helperText: 'Use the shortcut configured on your host. Windows CMD uses SUPER+R, then types cmd and Enter.',
          ),
        ),
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          value: c.agentConsent,
          controlAffinity: ListTileControlAffinity.leading,
          onChanged: running
              ? null
              : (value) => c.setAgentConsent(value ?? false),
          title: const Text('I authorize Grok to control this host'),
          subtitle: const Text(
            'The host is unlocked, uses English (US), and Caps Lock is off. Grok may open the terminal, type and press Enter during this session.',
          ),
        ),
        if (c.awaitingVerification || c.needsInspection)
          const Text(
            'Inspect and acknowledge the previous result in the Control tab first.',
          ),
        const SizedBox(height: 12),
        FilledButton.icon(
          onPressed:
              !running &&
                  c.connected &&
                  c.status?.usbReady == true &&
                  c.agentConsent &&
                  !c.awaitingVerification &&
                  !c.needsInspection
              ? () => c.startAgent(_serverUrl.text, _bridgeKey.text)
              : null,
          icon: const Icon(Icons.play_arrow),
          label: const Text('Start Grok bridge'),
        ),
        if (c.agent.starting)
          const Padding(
            padding: EdgeInsets.only(top: 12),
            child: LinearProgressIndicator(),
          ),
        if (running) ...[
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: () => c.agent.stop(reason: 'Stopped by the operator.'),
            icon: const Icon(Icons.stop),
            label: const Text('Stop bridge and disconnect'),
          ),
        ],
      ]),
      const SizedBox(height: 12),
      _section('3. Open Grok', [
        Text(
          c.agent.active
              ? 'Bridge active. You can now switch to Grok.'
              : 'Start the bridge before sending a task in Grok.',
        ),
        if (c.agent.active && c.agent.expiresAt != null)
          Text('Session ends at ${_time(c.agent.expiresAt!)}.'),
        const SizedBox(height: 8),
        const Text(
          'Add your service address followed by /mcp as a custom connector in Grok. Sign in with your SyntKey account (or the operator password for a single-owner server). Try: “Open the terminal and ask me to confirm it opened.”',
        ),
        const SizedBox(height: 8),
        const Text(
          'The bridge stays active for up to 30 minutes. Android shows a persistent Stop notification. Network or BLE failure ends the session; it does not resume automatically. Grok cannot see the host screen.',
        ),
        if (c.agent.lastOperation != null) ...[
          const SizedBox(height: 8),
          Text('Last request: ${c.agent.lastOperation}'),
        ],
      ]),
    ];
  }

  static String _time(DateTime time) =>
      '${time.hour.toString().padLeft(2, '0')}:${time.minute.toString().padLeft(2, '0')}:${time.second.toString().padLeft(2, '0')}';

  Widget _section(String title, List<Widget> children) => Card(
    margin: EdgeInsets.zero,
    child: Padding(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 16),
          ...children,
        ],
      ),
    ),
  );

  Widget _badge(String label, bool active) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 7),
    decoration: BoxDecoration(
      color: active ? const Color(0xffd9f3e7) : const Color(0xffeef0f1),
      borderRadius: BorderRadius.circular(30),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(
          active ? Icons.check_circle : Icons.radio_button_unchecked,
          size: 15,
          color: active ? const Color(0xff17664a) : const Color(0xff6a777d),
        ),
        const SizedBox(width: 6),
        Text(
          label,
          style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
        ),
      ],
    ),
  );

  Widget _notice(String message, IconData icon) => Container(
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(
      color: const Color(0xffffefcf),
      borderRadius: BorderRadius.circular(12),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: 20),
        const SizedBox(width: 10),
        Expanded(child: Text(message)),
      ],
    ),
  );
}
