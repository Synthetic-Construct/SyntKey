import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:syntkey_master/app.dart';
import 'package:syntkey_master/settings/setup_settings.dart';
import 'package:syntkey_master/state/master_controller.dart';

import 'support/fakes.dart';

void main() {
  testWidgets('changing the relay clears credentials and control consent', (
    tester,
  ) async {
    final controller = MasterController(
      FakeAdapter(),
      setup: SetupSettings(
        serverUrl: 'https://relay.example',
        bridgeKey: 'k' * 40,
      ),
    );
    await tester.pumpWidget(SyntKeyApp(controller: controller));
    await tester.tap(find.text('Grok').last);
    await tester.pumpAndSettle();
    Finder field(String label) => find.byWidgetPredicate(
      (widget) => widget is TextField && widget.decoration?.labelText == label,
    );
    final url = field('HTTPS relay URL');
    final code = field('Pairing code');
    await tester.scrollUntilVisible(
      url,
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(
      tester.widget<TextField>(url).controller!.text,
      'https://relay.example',
    );
    await tester.enterText(code, 'ABCDE23456');
    controller.setAgentConsent(true);
    await tester.enterText(url, 'https://other.example');
    await tester.pumpAndSettle();
    expect(controller.agentConsent, isFalse);
    expect(tester.widget<TextField>(code).controller!.text, isEmpty);
    await tester.ensureVisible(find.text('Advanced / self-hosted setup'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Advanced / self-hosted setup'));
    await tester.pumpAndSettle();
    final key = field('Bridge key');
    expect(tester.widget<TextField>(key).controller!.text, isEmpty);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('phone layout keeps output disabled before connection', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final controller = MasterController(FakeAdapter());
    await tester.pumpWidget(SyntKeyApp(controller: controller));
    expect(find.text('Find SyntKey'), findsOneWidget);
    await tester.tap(find.text('Control').last);
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.byKey(const Key('hello-button')),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    final button = tester.widget<FilledButton>(
      find.byKey(const Key('hello-button')),
    );
    expect(button.onPressed, isNull);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('operator verification is visible only after sending', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final controller = MasterController(
      FakeAdapter(),
      pollInterval: const Duration(days: 1),
    );
    await controller.connect(testDevice);
    controller.setPrepared(true);
    await tester.pumpWidget(SyntKeyApp(controller: controller));
    await tester.tap(find.text('Control').last);
    await tester.pumpAndSettle();
    expect(find.text('Yes, confirmed'), findsNothing);
    await controller.sendText('Hello Traveler');
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.text('Yes, confirmed'),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    await Scrollable.ensureVisible(
      tester.element(find.text('Yes, confirmed')),
      alignment: 0.5,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Yes, confirmed'));
    await tester.pumpAndSettle();
    expect(controller.outcome?.state, OutcomeState.verified);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets(
    'disabled test explains preparation and software control requirements',
    (tester) async {
      final adapter = FakeAdapter();
      adapter.transport.flags = 1;
      final controller = MasterController(
        adapter,
        pollInterval: const Duration(days: 1),
      );
      await controller.connect(testDevice);
      await tester.pumpWidget(SyntKeyApp(controller: controller));
      await tester.tap(find.text('Control').last);
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        find.byKey(const Key('hello-button')),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      final reason = find.byKey(const Key('send-blocked-reason'));
      final button = find.byKey(const Key('hello-button'));
      expect(tester.widget<Text>(reason).data, contains('The host is ready'));
      expect(tester.widget<FilledButton>(button).onPressed, isNull);
      controller.setPrepared(true);
      await tester.pump();
      expect(tester.widget<Text>(reason).data, contains('Enable control'));
      expect(tester.widget<FilledButton>(button).onPressed, isNull);
      final enable = find.byKey(const Key('enable-control-button'));
      await tester.scrollUntilVisible(
        enable,
        -150,
        scrollable: find.byType(Scrollable).first,
      );
      await Scrollable.ensureVisible(tester.element(enable), alignment: 0.5);
      await tester.pumpAndSettle();
      await tester.tap(enable);
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(
        button,
        150,
        scrollable: find.byType(Scrollable).first,
      );
      expect(reason, findsNothing);
      expect(tester.widget<FilledButton>(button).onPressed, isNotNull);
      expect(adapter.transport.frames.last[1], 5);
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox.shrink());
    },
  );
}
