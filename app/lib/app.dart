import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'state/master_controller.dart';
import 'ui/master_screen.dart';

class SyntKeyApp extends StatefulWidget {
  const SyntKeyApp({super.key, required this.controller});
  final MasterController controller;

  @override
  State<SyntKeyApp> createState() => _SyntKeyAppState();
}

class _SyntKeyAppState extends State<SyntKeyApp> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Permission dialogs trigger inactive; only leaving the app ends the session.
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached) {
      final agent = widget.controller.agent;
      if (!agent.active && !agent.starting && !agent.importing) {
        unawaited(widget.controller.disconnect(background: true));
      }
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    widget.controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'SyntKey Master',
    debugShowCheckedModeBanner: false,
    theme: ThemeData(
      useMaterial3: true,
      colorScheme: ColorScheme.fromSeed(
        seedColor: const Color(0xff006d65),
        brightness: Brightness.light,
      ),
      scaffoldBackgroundColor: const Color(0xfff3f6f7),
      appBarTheme: const AppBarTheme(
        backgroundColor: Color(0xfff3f6f7),
        centerTitle: false,
      ),
      inputDecorationTheme: const InputDecorationTheme(
        border: OutlineInputBorder(),
        filled: true,
        fillColor: Colors.white,
      ),
      cardTheme: CardThemeData(
        color: Colors.white,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
          side: const BorderSide(color: Color(0xffe0e8e7)),
        ),
      ),
    ),
    home: MasterScreen(controller: widget.controller),
  );
}
