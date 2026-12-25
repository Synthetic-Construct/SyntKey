package dev.syntkey.syntkey_master

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager

class BridgeService : Service() {
    private var wakeLock: PowerManager.WakeLock? = null
    private val handler = Handler(Looper.getMainLooper())
    private val expire = Runnable { BridgeRuntime.stopRequested(); stopSelf() }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "STOP") {
            BridgeRuntime.stopRequested()
            stopSelf()
            return START_NOT_STICKY
        }
        try {
            val manager = getSystemService(NotificationManager::class.java)
            if (Build.VERSION.SDK_INT >= 26) manager.createNotificationChannel(
                NotificationChannel("syntkey_bridge", "SyntKey Grok bridge", NotificationManager.IMPORTANCE_LOW))
            val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            val stop = PendingIntent.getService(this, 1, Intent(this, BridgeService::class.java).setAction("STOP"), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            val builder = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, "syntkey_bridge") else Notification.Builder(this)
            val notification = builder.setSmallIcon(R.drawable.ic_syntkey)
                .setContentTitle("SyntKey bridge is active")
                .setContentText("Grok can send keyboard actions. Tap Stop to disconnect.")
                .setOngoing(true).setContentIntent(open)
                .addAction(Notification.Action.Builder(null, "Stop", stop).build()).build()
            if (Build.VERSION.SDK_INT >= 29) startForeground(301, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
            else startForeground(301, notification)
            if (wakeLock == null) {
                wakeLock = (getSystemService(POWER_SERVICE) as PowerManager).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "SyntKey:Bridge")
                wakeLock!!.acquire(31 * 60 * 1000L)
            }
            handler.removeCallbacks(expire)
            handler.postDelayed(expire, 30 * 60 * 1000L)
            BridgeRuntime.started()
        } catch (error: Exception) {
            BridgeRuntime.failed(error.message ?: "Cannot keep the Bluetooth bridge active.")
            stopSelf()
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        handler.removeCallbacks(expire)
        wakeLock?.let { if (it.isHeld) it.release() }
        wakeLock = null
        BridgeRuntime.stopRequested()
        super.onDestroy()
    }
}
