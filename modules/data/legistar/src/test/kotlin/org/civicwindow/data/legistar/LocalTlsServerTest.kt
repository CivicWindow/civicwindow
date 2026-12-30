package org.civicwindow.data.legistar

import java.net.URI
import java.security.KeyPairGenerator
import java.security.cert.CertificateException
import javax.net.ssl.SSLException
import javax.net.ssl.SSLPeerUnverifiedException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** The local TLS server and its certificate, which the one-request tests rely on. */
class LocalTlsServerTest {
    private val url = URI("https://127.0.0.1/x").toURL()

    // 7 is the kind "IP address".
    @Test
    fun theCertificateIsReadAndNamesTheAddressOnly() {
        val pair = KeyPairGenerator.getInstance("RSA").apply { initialize(2048) }.generateKeyPair()
        val certificate = TestTls.selfSigned(pair)

        certificate.checkValidity()
        certificate.verify(pair.public)
        val names = certificate.subjectAlternativeNames.map { it.toList() }
        assertEquals(listOf(listOf<Any>(7, "127.0.0.1")), names)
    }

    @Test
    fun aTrustedConnectionGetsTheReply() {
        LocalServer { http("200 OK", "[]") }.use { server ->
            val connection = server.connect(url)
            connection.connectTimeout = WAIT
            connection.readTimeout = WAIT

            assertEquals(200, connection.responseCode)
            assertEquals(listOf("GET /x HTTP/1.1"), server.requests)
        }
    }

    @Test
    fun anUnknownCertificateAndAWrongNameAreRefused() {
        LocalServer { http("200 OK", "[]") }.use { server ->
            for (connection in listOf(server.open(url), server.connect(url, "localhost"))) {
                val before = server.connections
                connection.connectTimeout = WAIT
                connection.readTimeout = WAIT

                // Any other failure, such as a handshake that stalls, is not a refusal. On a
                // PC the certificate is the cause. Android reports a wrong name by its type.
                val failure = assertThrows(SSLException::class.java) { connection.responseCode }
                val causes = generateSequence<Throwable>(failure) { it.cause }
                assertTrue(
                    "not refused for the certificate or the name: $failure",
                    failure is SSLPeerUnverifiedException ||
                        causes.any { it is CertificateException }
                )
                assertTrue("the server was not reached", server.connections > before)
            }
            assertEquals(0, server.requests.size)
        }
    }

    private companion object {
        const val WAIT = 5_000
    }
}
