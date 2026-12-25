package dev.syntkey.syntkey_master

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import android.content.Context
import android.content.Intent
import android.os.Bundle

class MainActivity : FlutterActivity() {
    override fun provideFlutterEngine(context: Context): FlutterEngine = BridgeRuntime.engine(context)
    override fun shouldDestroyEngineWithHost(): Boolean = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        BridgeRuntime.activity = java.lang.ref.WeakReference(this)
        SetupActions.receive(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        SetupActions.receive(intent)
    }

    override fun onDestroy() {
        if (BridgeRuntime.activity.get() === this) BridgeRuntime.activity.clear()
        super.onDestroy()
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        super.onRequestPermissionsResult(code, permissions, results)
        BridgeRuntime.permissionResult(this, code, results)
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        BridgeRuntime.fileResult(this, requestCode, resultCode, data)
    }
}
