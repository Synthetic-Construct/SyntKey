package dev.syntkey.syntkey_master

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.embedding.engine.dart.DartExecutor
import io.flutter.plugin.common.MethodChannel
import java.lang.ref.WeakReference

/** A cached engine stays alive while the foreground service owns the process. */
object BridgeRuntime {
    private var cachedEngine: FlutterEngine? = null
    private var channel: MethodChannel? = null
    var activity = WeakReference<Activity>(null)
    private var startResult: MethodChannel.Result? = null
    private var fileResult: MethodChannel.Result? = null
    private const val NOTIFICATION_REQUEST = 8421
    private const val FILE_REQUEST = 8422

    fun engine(context: Context): FlutterEngine {
        cachedEngine?.let { return it }
        val app = context.applicationContext
        val engine = FlutterEngine(app)
        cachedEngine = engine
        SetupActions.configure(app, engine.dartExecutor.binaryMessenger)
        channel = MethodChannel(engine.dartExecutor.binaryMessenger, "dev.syntkey/bridge")
        channel!!.setMethodCallHandler { call, result ->
            when (call.method) {
                "readSettings" -> {
                    try { result.success(SetupStorage.read(app)) }
                    catch (_: Exception) { result.error("settings", "Saved setup could not be opened. Link this app again.", null) }
                }
                "writeSettings" -> {
                    try { SetupStorage.write(app, call.arguments as String); result.success(null) }
                    catch (_: Exception) { result.error("settings", "Setup could not be saved.", null) }
                }
                "start" -> {
                    val screen = activity.get()
                    if (screen == null) {
                        result.error("foreground_required", "Open SyntKey to start the bridge.", null)
                    } else if (startResult != null) {
                        result.error("busy", "Bridge startup is already in progress.", null)
                    } else {
                        startResult = result
                        if (Build.VERSION.SDK_INT >= 33 && screen.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                            screen.requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), NOTIFICATION_REQUEST)
                        } else startService(app)
                    }
                }
                "stop" -> {
                    app.stopService(Intent(app, BridgeService::class.java))
                    startResult?.error("cancelled", "Bridge startup cancelled.", null)
                    startResult = null
                    result.success(null)
                }
                "importConfig" -> {
                    val screen = activity.get()
                    if (screen == null || fileResult != null) {
                        result.error("unavailable", "Open SyntKey before importing a setup file.", null)
                    } else {
                        fileResult = result
                        try {
                            screen.startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                                addCategory(Intent.CATEGORY_OPENABLE)
                                type = "*/*"
                            }, FILE_REQUEST)
                        } catch (error: Exception) {
                            fileResult = null
                            result.error("file_picker", error.message, null)
                        }
                    }
                }
                else -> result.notImplemented()
            }
        }
        engine.dartExecutor.executeDartEntrypoint(DartExecutor.DartEntrypoint.createDefault())
        return engine
    }

    private fun startService(context: Context) {
        try {
            val intent = Intent(context, BridgeService::class.java)
            if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent)
            else context.startService(intent)
        } catch (error: Exception) {
            failed(error.message ?: "Unable to start foreground service.")
        }
    }

    fun permissionResult(context: Context, code: Int, results: IntArray) {
        if (code != NOTIFICATION_REQUEST || startResult == null) return
        if (results.firstOrNull() == PackageManager.PERMISSION_GRANTED) startService(context)
        else failed("Allow notifications so the active bridge and Stop action remain visible.")
    }

    fun started() {
        startResult?.success(null)
        startResult = null
    }

    fun failed(message: String) {
        startResult?.error("background_service", message, null)
        startResult = null
    }

    fun stopRequested() {
        channel?.invokeMethod("stopRequested", null)
    }

    fun fileResult(context: Context, code: Int, result: Int, data: Intent?) {
        if (code != FILE_REQUEST) return
        val pending = fileResult ?: return
        fileResult = null
        if (result != Activity.RESULT_OK || data?.data == null) {
            pending.success(null)
            return
        }
        try {
            val bytes = context.contentResolver.openInputStream(data.data!!)?.use { input ->
                val output = java.io.ByteArrayOutputStream()
                val buffer = ByteArray(1024)
                while (output.size() <= 8192) {
                    val count = input.read(buffer, 0, minOf(buffer.size, 8193 - output.size()))
                    if (count < 0) break
                    output.write(buffer, 0, count)
                }
                output.toByteArray()
            }
                ?: throw IllegalArgumentException("Cannot read the setup file.")
            require(bytes.size <= 8192) { "Setup file is too large." }
            pending.success(String(bytes, Charsets.UTF_8))
        } catch (error: Exception) {
            pending.error("invalid_file", error.message, null)
        }
    }
}
