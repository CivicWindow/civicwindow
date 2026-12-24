package org.civicwindow.app.navigation

import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.navigation.compose.ComposeNavigator
import androidx.navigation.testing.TestNavHostController
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Rule
import org.junit.Test

class CivicWindowNavHostTest {
    @get:Rule
    val composeTestRule = createComposeRule()

    private lateinit var navController: TestNavHostController

    @Before
    fun setupNavHost() {
        composeTestRule.setContent {
            navController = TestNavHostController(LocalContext.current).apply {
                navigatorProvider.addNavigator(ComposeNavigator())
            }
            CivicWindowNavHost(
                appName = "CivicWindow",
                navController = navController
            )
        }
    }

    @Test
    fun firstRunFlow_navigatesFromWelcomeToDiscovery() {
        assertEquals(
            CivicWindowRoute.Welcome.route,
            navController.currentBackStackEntry?.destination?.route
        )

        composeTestRule.onNodeWithText("Continue to jurisdictions").performClick()
        assertEquals(
            CivicWindowRoute.ChooseJurisdictions.route,
            navController.currentBackStackEntry?.destination?.route
        )

        composeTestRule.onNodeWithText("Continue to interests").performClick()
        assertEquals(
            CivicWindowRoute.YourInterests.route,
            navController.currentBackStackEntry?.destination?.route
        )

        composeTestRule.onNodeWithText("Open Discovery").performClick()
        assertEquals(
            CivicWindowRoute.Discovery.route,
            navController.currentBackStackEntry?.destination?.route
        )
    }

    @Test
    fun discoveryHub_canNavigateToAllOtherRoutes() {
        composeTestRule.runOnUiThread {
            navController.navigate(CivicWindowRoute.Discovery.route)
        }

        val targetRoutes = CivicWindowRoute.entries.filterNot { it == CivicWindowRoute.Discovery }
        targetRoutes.forEach { target ->
            composeTestRule.runOnUiThread {
                navController.navigate(target.route)
            }
            assertEquals(
                target.route,
                navController.currentBackStackEntry?.destination?.route
            )
        }
    }
}
