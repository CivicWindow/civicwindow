package org.civicwindow.data.legistar

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.math.BigInteger
import java.net.InetAddress
import java.net.Proxy
import java.net.ServerSocket
import java.net.URI
import java.net.URL
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.Signature
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import javax.security.auth.x500.X500Principal

// The local TLS server of the one-request tests. The key and the certificate are made in memory
// at each run: nothing is written to a file, and no key is in the repository. The server listens
// on 127.0.0.1 only. It uses java and javax classes only.

internal fun http(status: String, body: String = "", header: String = ""): ByteArray {
    val length = body.toByteArray().size
    val head = "HTTP/1.1 $status\r\n${header}Content-Length: $length\r\nConnection: close\r\n\r\n"
    return (head + body).toByteArray()
}

/** A certificate for 127.0.0.1, made for this test run and kept in memory only. */
internal object TestTls {
    // The word of a key store that lives in memory. It protects nothing.
    private const val WORD = "changeit"

    private const val INTEGER = 0x02
    private const val BIT_STRING = 0x03
    private const val OCTET_STRING = 0x04
    private const val OBJECT_ID = 0x06
    private const val UTC_TIME = 0x17
    private const val SEQUENCE = 0x30
    private const val IP_ADDRESS = 0x87
    private const val VERSION = 0xA0
    private const val EXTENSIONS = 0xA3

    // 2.5.29.17, subjectAltName.
    private val SUBJECT_ALT_NAME = byteArrayOf(0x55, 0x1D, 0x11)

    // sha256WithRSAEncryption, 1.2.840.113549.1.1.11, with its NULL parameter.
    private val SHA256_WITH_RSA = intArrayOf(
        0x30, 0x0D, 0x06, 0x09, 0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D, 0x01, 0x01, 0x0B, 0x05, 0x00
    ).map { it.toByte() }.toByteArray()

    private val UTC = DateTimeFormatter.ofPattern("yyMMddHHmmss'Z'").withZone(ZoneOffset.UTC)

    val context: SSLContext by lazy(::build)

    private fun build(): SSLContext {
        val pair = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
        val certificate = selfSigned(pair)
        val own = emptyStore()
        own.setKeyEntry("server", pair.private, WORD.toCharArray(), arrayOf(certificate))
        val keys = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
        keys.init(own, WORD.toCharArray())
        val anchors = emptyStore()
        anchors.setCertificateEntry("server", certificate)
        val trusted = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        trusted.init(anchors)
        val context = SSLContext.getInstance("TLS")
        context.init(keys.keyManagers, trusted.trustManagers, null)
        return context
    }

    private fun emptyStore(): KeyStore =
        KeyStore.getInstance(KeyStore.getDefaultType()).apply { load(null, null) }

    /** A version 3 certificate signed with its own key. Its one name is the address 127.0.0.1. */
    fun selfSigned(pair: KeyPair, now: Instant = Instant.now()): X509Certificate {
        val name = X500Principal("CN=127.0.0.1").encoded
        val names = der(SEQUENCE, der(IP_ADDRESS, byteArrayOf(127, 0, 0, 1)))
        val extension = der(SEQUENCE, der(OBJECT_ID, SUBJECT_ALT_NAME), der(OCTET_STRING, names))
        val signed = der(
            SEQUENCE,
            der(VERSION, der(INTEGER, byteArrayOf(2))),
            der(INTEGER, byteArrayOf(1)),
            SHA256_WITH_RSA,
            name,
            der(SEQUENCE, time(now.minus(1, ChronoUnit.DAYS)), time(now.plus(2, ChronoUnit.DAYS))),
            name,
            pair.public.encoded,
            der(EXTENSIONS, der(SEQUENCE, extension))
        )
        val signature = Signature.getInstance("SHA256withRSA").run {
            initSign(pair.private)
            update(signed)
            sign()
        }
        val whole =
            der(SEQUENCE, signed, SHA256_WITH_RSA, der(BIT_STRING, byteArrayOf(0), signature))
        return CertificateFactory.getInstance("X.509")
            .generateCertificate(ByteArrayInputStream(whole)) as X509Certificate
    }

    private fun time(moment: Instant): ByteArray =
        der(UTC_TIME, UTC.format(moment).toByteArray(Charsets.US_ASCII))

    /** One DER value: the tag, the length of the parts together, then the parts. */
    private fun der(tag: Int, vararg parts: ByteArray): ByteArray {
        val body = ByteArrayOutputStream()
        parts.forEach { body.write(it) }
        val out = ByteArrayOutputStream()
        out.write(tag)
        val size = body.size()
        if (size < 0x80) {
            out.write(size)
        } else {
            val length = BigInteger.valueOf(size.toLong())
                .toByteArray()
                .dropWhile { it == 0.toByte() }
            out.write(0x80 or length.size)
            length.forEach { out.write(it.toInt()) }
        }
        out.write(body.toByteArray())
        return out.toByteArray()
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
