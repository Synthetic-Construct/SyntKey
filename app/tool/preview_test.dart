// Generate screenshots from fake hardware, without touching any BLE device.
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:syntkey_master/app.dart';
import 'package:syntkey_master/state/master_controller.dart';

import '../test/support/fakes.dart';

void main() {
  testWidgets('capture phone UI with simulated hardware', (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final fonts = FontLoader('Roboto');
    fonts.addFont(
      Future.value(
        ByteData.sublistView(
          File(
            '.tools/flutter/bin/cache/artifacts/material_fonts/Roboto-Regular.ttf',
          ).readAsBytesSync(),
        ),
      ),
    );
    await fonts.load();
    final icons = FontLoader('MaterialIcons');
    icons.addFont(
      Future.value(
        ByteData.sublistView(
          File(
            '.tools/flutter/bin/cache/artifacts/material_fonts/MaterialIcons-Regular.otf',
          ).readAsBytesSync(),
        ),
      ),
    );
    await icons.load();
    final controller = MasterController(
      FakeAdapter(),
      pollInterval: const Duration(days: 1),
    );
    final boundary = GlobalKey();
    await tester.pumpWidget(
      RepaintBoundary(
        key: boundary,
        child: SyntKeyApp(controller: controller),
      ),
    );
    await tester.pumpAndSettle();
    Future<void> capture(String name) async {
      await tester.runAsync(() async {
        final render =
            boundary.currentContext!.findRenderObject()!
                as RenderRepaintBoundary;
        final image = await render.toImage(pixelRatio: 2);
        final data = (await image.toByteData(format: ui.ImageByteFormat.png))!;
        final file = File('build/previews/$name.png');
        file.parent.createSync(recursive: true);
        await file.writeAsBytes(data.buffer.asUint8List());
        image.dispose();
      });
    }

    await capture('connection');
    await tester.tap(find.text('Grok').last);
    await tester.pumpAndSettle();
    await capture('grok');
    await tester.tap(find.text('Connection').last);
    await tester.pumpAndSettle();
    await controller.connect(testDevice);
    controller.setPrepared(true);
    await tester.tap(find.text('Control').last);
    await tester.pumpAndSettle();
    await controller.sendText('Hello Traveler');
    await tester.pumpAndSettle();
    await capture('verification');
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
