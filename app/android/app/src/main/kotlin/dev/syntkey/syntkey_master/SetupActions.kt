package dev.syntkey.syntkey_master

import android.content.Context
import android.content.Intent
import android.net.Uri
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodChannel

object SetupActions {
    private var channel: MethodChannel? = null
    private var pending: String? = null
    private var ready = false
    private var scanning = false
    fun configure(context: Context, messenger: BinaryMessenger) {
        channel = MethodChannel(messenger, "dev.syntkey/setup")
        channel!!.setMethodCallHandler { call, result ->
            when (call.method) {
                "pendingLink" -> { ready = true; result.success(pending); pending = null }
                "openUrl" -> {
                    try {
                        val uri = Uri.parse(call.arguments as String)
                        require(uri.scheme == "https" && !uri.host.isNullOrEmpty() && uri.userInfo == null)
                        context.startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                        result.success(null)
                    } catch (_: Exception) { result.error("browser", "Could not open the account page.", null) }
                }
                "scan" -> {
                    if (scanning) result.error("busy", "A scan is already open.", null)
                    else {
                        scanning = true
                        val options = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).enableAutoZoom().build()
                        GmsBarcodeScanning.getClient(context, options).startScan()
                            .addOnSuccessListener { scanning = false; result.success(it.rawValue) }
                            .addOnCanceledListener { scanning = false; result.success(null) }
                            .addOnFailureListener { scanning = false; result.error("scanner", "Scanner unavailable. Enter the pairing code instead.", null) }
                    }
                }
                else -> result.notImplemented()
            }
        }
    }
    fun receive(intent: Intent?) {
        val uri = intent?.data ?: return
        if (uri.scheme != "syntkey" || uri.host != "connect" || uri.toString().length > 2048) return
        if (ready) channel?.invokeMethod("setupLink", uri.toString())
        else pending = uri.toString()
    }
}
