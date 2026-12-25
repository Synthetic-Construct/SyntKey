import 'package:material_ui/material_ui.dart';

import 'app.dart';
import 'ble/universal_ble_adapter.dart';
import 'state/master_controller.dart';
import 'settings/setup_settings.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final store = DeviceSettingsStore();
  SetupSettings? setup;
  String? error;
  try {
    setup = await store.read();
  } catch (_) {
    error = 'Saved setup could not be opened. Configure the host and link this app again.';
  }
  final controller = MasterController(
    UniversalBleAdapter(),
    settingsStore: store,
    setup: setup,
  );
  controller.message = error;
  runApp(SyntKeyApp(controller: controller));
}
