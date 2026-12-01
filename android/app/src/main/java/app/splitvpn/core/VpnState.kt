package app.splitvpn.core

import kotlinx.coroutines.flow.MutableStateFlow

enum class Status { Stopped, Starting, Started, Stopping }

object VpnState {
    val status = MutableStateFlow(Status.Stopped)
    val error = MutableStateFlow<String?>(null)
    val since = MutableStateFlow(0L)
}
