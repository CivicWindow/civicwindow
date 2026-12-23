package org.civicwindow.data.legistar

import java.io.File
import java.io.IOException
import java.net.InetAddress
import java.net.Proxy
import java.net.ServerSocket
import java.net.URI
import java.net.URL
import java.nio.file.Files
import java.security.KeyStore
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory

internal fun http(status: String, body: String = "", header: String = ""): ByteArray {
    val length = body.toByteArray().size
    val head = "HTTP/1.1 $status\r\n${header}Content-Length: $length\r\nConnection: close\r\n\r\n"
    return (head + body).toByteArray()
}

/** A certificate for 127.0.0.1, made for this test run and kept in no file afterwards. */
internal object TestTls {
    private const val WORD = "changeit"

    val context: SSLContext by lazy(::build)

    private fun build(): SSLContext {
        val folder = Files.createTempDirectory("count-check-tls").toFile()
        val store = File(folder, "server.p12")
        val windows = System.getProperty("os.name").startsWith("Windows")
        val name = if (windows) "bin/keytool.exe" else "bin/keytool"
        val command = listOf(
            File(System.getProperty("java.home"), name).path,
            "-genkeypair", "-alias", "server", "-keyalg", "RSA", "-keysize", "2048",
            "-validity", "2", "-dname", "CN=127.0.0.1", "-ext", "SAN=ip:127.0.0.1",
            "-storetype", "PKCS12", "-keystore", store.path, "-storepass", WORD
        )
        val process = ProcessBuilder(command).redirectErrorStream(true).start()
        val said = process.inputStream.bufferedReader().readText()
        check(process.waitFor() == 0) { said }
        val keys = KeyStore.getInstance("PKCS12")
        store.inputStream().use { keys.load(it, WORD.toCharArray()) }
        folder.deleteRecursively()
        val own = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
        own.init(keys, WORD.toCharArray())
        val trusted = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        trusted.init(keys)
        val context = SSLContext.getInstance("TLS")
        context.init(own.keyManagers, trusted.trustManagers, null)
        return context
    }
}

/** A TLS server on 127.0.0.1. [answer] gets a request line and gives the reply, or null. */
internal class LocalServer(private val answer: (String) -> ByteArray?) : AutoCloseable {
    private val socket: ServerSocket = TestTls.context.serverSocketFactory
        .createServerSocket(0, 10, InetAddress.getByName("127.0.0.1"))
    private val received = CopyOnWriteArrayList<String>()
    private val opened = AtomicInteger()
    private val thread = Thread(::serve)

    val requests: List<String>
        get() = received.toList()

    /** The connections the server accepted, whether or not a request came over them. */
    val connections: Int
        get() = opened.get()

    init {
        thread.isDaemon = true
        thread.start()
    }

    /** A connection to this server for the path of [url], with the platform's own trust. */
    fun open(url: URL, host: String = "127.0.0.1"): HttpsURLConnection {
        val local = URI("https://$host:${socket.localPort}${url.file}").toURL()
        return local.openConnection(Proxy.NO_PROXY) as HttpsURLConnection
    }

    /** The same, trusting this server's certificate. */
    fun connect(url: URL, host: String = "127.0.0.1"): HttpsURLConnection {
        val connection = open(url, host)
        connection.sslSocketFactory = TestTls.context.socketFactory
        return connection
    }

    private fun serve() {
        while (!socket.isClosed) {
            try {
                socket.accept().use { client ->
                    opened.incrementAndGet()
                    client.soTimeout = 5_000
                    val reader = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                    val first = reader.readLine() ?: return@use
                    var header = reader.readLine()
                    while (!header.isNullOrEmpty()) header = reader.readLine()
                    received.add(first)
                    answer(first)?.let { reply ->
                        client.getOutputStream().write(reply)
                        client.getOutputStream().flush()
                    }
                }
            } catch (_: IOException) {
                // The server was closed, or the client gave up.
            }
        }
    }

    override fun close() {
        socket.close()
        thread.join(1_000)
    }
}
