class KeyShortcut {
  const KeyShortcut(this.modifiers, this.usage, this.label);
  final int modifiers;
  final int usage;
  final String label;

  factory KeyShortcut.parse(String value) {
    final parts = value.toUpperCase().split('+').map((p) => p.trim()).toList();
    if (parts.isEmpty || parts.any((p) => p.isEmpty)) {
      throw const FormatException('Enter a shortcut such as SUPER+ENTER.');
    }
    const masks = {'CTRL': 1, 'SHIFT': 2, 'ALT': 4, 'SUPER': 8};
    var modifiers = 0;
    for (final part in parts.take(parts.length - 1)) {
      final mask = masks[part];
      if (mask == null || modifiers & mask != 0) {
        throw const FormatException('Use CTRL, SHIFT, ALT or SUPER once each.');
      }
      modifiers |= mask;
    }
    final key = parts.last;
    const special = {
      'ENTER': 0x28,
      'ESC': 0x29,
      'BACKSPACE': 0x2a,
      'TAB': 0x2b,
      'SPACE': 0x2c,
      'HOME': 0x4a,
      'PAGEUP': 0x4b,
      'DELETE': 0x4c,
      'END': 0x4d,
      'PAGEDOWN': 0x4e,
      'RIGHT': 0x4f,
      'LEFT': 0x50,
      'DOWN': 0x51,
      'UP': 0x52,
    };
    int? usage = special[key];
    if (key.length == 1) {
      final code = key.codeUnitAt(0);
      if (code >= 65 && code <= 90) usage = code - 65 + 4;
      if (code >= 49 && code <= 57) usage = code - 49 + 0x1e;
      if (key == '0') usage = 0x27;
    }
    final function = RegExp(r'^F([1-9]|1[0-2])$').firstMatch(key);
    if (function != null) usage = int.parse(function.group(1)!) + 0x39;
    if (usage == null) {
      throw const FormatException(
        'Unsupported shortcut key. Use letters, digits, F1–F12 or a named key.',
      );
    }
    return KeyShortcut(modifiers, usage, parts.join('+'));
  }
}
