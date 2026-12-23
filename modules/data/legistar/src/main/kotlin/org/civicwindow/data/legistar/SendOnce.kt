package org.civicwindow.data.legistar

import java.io.IOException
import java.net.InetAddress
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLSocketFactory

/**
 * Lets [connection] send its request once.
 *
 * Java sends a GET a second time on its own when the server closes the connection without an
 * answer. That takes a second socket, and the factory set here gives only one. The socket still
 * comes from the factory the connection had, so the certificate and host checks stay.
 * Tested on Java 17. Not tested on Android.
 */
internal fun sendOnce(connection: HttpsURLConnection): HttpsURLConnection {
    connection.sslSocketFactory = OneSocketFactory(connection.sslSocketFactory)
    return connection
}

private class OneSocketFactory(private val inner: SSLSocketFactory) : SSLSocketFactory() {
    private val used = AtomicBoolean(false)

    private fun <T> once(make: () -> T): T {
        if (!used.compareAndSet(false, true)) throw IOException("a second socket is refused")
        return make()
    }

    override fun getDefaultCipherSuites(): Array<String> = inner.defaultCipherSuites

    override fun getSupportedCipherSuites(): Array<String> = inner.supportedCipherSuites

    override fun createSocket(): Socket = once { inner.createSocket() }

    override fun createSocket(socket: Socket, host: String, port: Int, autoClose: Boolean): Socket =
        once { inner.createSocket(socket, host, port, autoClose) }

    override fun createSocket(host: String, port: Int): Socket =
        once { inner.createSocket(host, port) }

    override fun createSocket(
        host: String,
        port: Int,
        localHost: InetAddress,
        localPort: Int
    ): Socket = once { inner.createSocket(host, port, localHost, localPort) }

    override fun createSocket(host: InetAddress, port: Int): Socket =
        once { inner.createSocket(host, port) }

    override fun createSocket(
        address: InetAddress,
        port: Int,
        localAddress: InetAddress,
        localPort: Int
    ): Socket = once { inner.createSocket(address, port, localAddress, localPort) }
}
