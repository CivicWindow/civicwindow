package org.civicwindow.app.navigation

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import org.civicwindow.discovery.DiscoveryHome

enum class CivicWindowRoute(val route: String) {
    Welcome("welcome"),
    ChooseJurisdictions("choose_jurisdictions"),
    YourInterests("your_interests"),
    Discovery("discovery"),
    RecordAndEvidence("record_and_evidence"),
    RefreshStatus("refresh_status"),
    Notifications("notifications"),
    EvidencePack("evidence_pack"),
    LocalData("local_data")
}

@Composable
fun CivicWindowNavHost(
    appName: String,
    modifier: Modifier = Modifier,
    navController: NavHostController = rememberNavController(),
    startDestination: String = CivicWindowRoute.Welcome.route
) {
    NavHost(
        navController = navController,
        startDestination = startDestination,
        modifier = modifier
    ) {
        composable(CivicWindowRoute.Welcome.route) {
            RoutePlaceholder(
                title = "Welcome",
                section = "FIRST RUN",
                primaryActionLabel = "Continue to jurisdictions",
                onPrimaryAction = {
                    navController.navigate(CivicWindowRoute.ChooseJurisdictions.route)
                }
            )
        }
        composable(CivicWindowRoute.ChooseJurisdictions.route) {
            RoutePlaceholder(
                title = "Choose jurisdictions",
                section = "FIRST RUN",
                primaryActionLabel = "Continue to interests",
                onPrimaryAction = { navController.navigate(CivicWindowRoute.YourInterests.route) },
                onBack = { navController.popBackStack() }
            )
        }
        composable(CivicWindowRoute.YourInterests.route) {
            RoutePlaceholder(
                title = "Your interests",
                section = "FIRST RUN",
                primaryActionLabel = "Open Discovery",
                onPrimaryAction = {
                    navController.navigate(CivicWindowRoute.Discovery.route) {
                        popUpTo(CivicWindowRoute.Welcome.route) { inclusive = true }
                    }
                },
                onBack = { navController.popBackStack() }
            )
        }
        composable(CivicWindowRoute.Discovery.route) {
            Column(modifier = Modifier.fillMaxSize()) {
                DiscoveryHome(
                    appName = appName
                    // modifier = Modifier.weight(1f),
                )
                // Temporary L224 hub controls (or a modal sheet) exposing the other 8 routes
                // so navigation tests and reviewers can reach every placeholder from Discovery.
            }
        }
        composable(CivicWindowRoute.RecordAndEvidence.route) {
            RoutePlaceholder(
                title = "Record and evidence",
                section = "MAIN",
                primaryActionLabel = "Evidence pack",
                onPrimaryAction = { navController.navigate(CivicWindowRoute.EvidencePack.route) },
                onBack = { navController.popBackStack() }
            )
        }
        composable(CivicWindowRoute.RefreshStatus.route) {
            RoutePlaceholder(
                title = "Refresh status",
                section = "MAIN",
                primaryActionLabel = "Back to Discovery",
                onPrimaryAction = { navController.navigate(CivicWindowRoute.Discovery.route) },
                onBack = { navController.popBackStack() }
            )
        }
        composable(CivicWindowRoute.Notifications.route) {
            RoutePlaceholder(
                title = "Notifications",
                section = "SETTINGS",
                primaryActionLabel = "Local data",
                onPrimaryAction = { navController.navigate(CivicWindowRoute.LocalData.route) },
                onBack = { navController.popBackStack() }
            )
        }
        composable(CivicWindowRoute.EvidencePack.route) {
            RoutePlaceholder(
                title = "Evidence Pack",
                section = "MAIN",
                primaryActionLabel = "Refresh status",
                onPrimaryAction = { navController.navigate(CivicWindowRoute.RefreshStatus.route) },
                onBack = { navController.popBackStack() }
            )
        }
        composable(CivicWindowRoute.LocalData.route) {
            RoutePlaceholder(
                title = "Local data",
                section = "SETTINGS",
                primaryActionLabel = "Notifications",
                onPrimaryAction = { navController.navigate(CivicWindowRoute.Notifications.route) },
                onBack = { navController.popBackStack() }
            )
        }
    }
}

@Composable
private fun RoutePlaceholder(
    title: String,
    section: String,
    primaryActionLabel: String,
    onPrimaryAction: () -> Unit,
    onBack: (() -> Unit)? = null
) {
    Scaffold { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(24.dp),
            verticalArrangement = Arrangement.Center
        ) {
            Text(text = section, style = MaterialTheme.typography.labelMedium)
            Spacer(modifier = Modifier.height(8.dp))
            Text(text = title, style = MaterialTheme.typography.headlineMedium)
            Spacer(modifier = Modifier.height(24.dp))
            Button(onClick = onPrimaryAction) {
                Text(text = primaryActionLabel)
            }
            if (onBack != null) {
                Spacer(modifier = Modifier.height(12.dp))
                OutlinedButton(onClick = onBack) {
                    Text(text = "Back")
                }
            }
        }
    }
}
