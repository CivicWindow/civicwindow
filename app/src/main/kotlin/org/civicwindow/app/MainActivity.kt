// Enforcement: ktlint and Android Lint check this file in `check` and in the
// `android-static-analysis` job of CI (ADR-0006), which runs for `dev` and `main`; detekt is
// added later.
package org.civicwindow.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.ui.res.stringResource
import org.civicwindow.app.navigation.CivicWindowNavHost
import org.civicwindow.discovery.DiscoveryHome

/**
 * The launcher activity of the app.
 *
 * It shows the discovery home screen and passes it the app name from this module's resources.
 */
class MainActivity : ComponentActivity() {
    /** Creates the activity and sets its Compose content. */
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            CivicWindowNavHost(appName = stringResource(R.string.app_name))
        }
    }
}
