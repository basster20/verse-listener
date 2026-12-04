import QtQuick
import "outputs"
import "panels"
import "shell"
import "workspaces"

/*
 * Operator window, implemented as the VSL operator shell:
 * 64px navigation bar over the Scriptures / Slides / Themes workspaces.
 * Overlays, toast and shortcuts are unchanged from the verified N-1 build.
 */
Rectangle {
    id: root

    color: Design.bgApp

    Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }

    Navbar {
        id: navbar
        width: parent.width
        height: 64
    }

    /*
     * The broadcast canvas now lives in its own off-screen window (see
     * vsl.outputs.renderer.BroadcastRenderer), so minimizing or hiding this
     * operator window cannot stop NDI rendering.
     */

    ScripturesWorkspace {
        anchors.top: navbar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        visible: App.ui.feature === "scriptures"
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }

    SlidesWorkspace {
        anchors.top: navbar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        visible: App.ui.feature === "slides"
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }

    DesignerWorkspace {
        anchors.top: navbar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        visible: App.ui.feature === "themes"
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
    }

    OutputsOverlay {
        anchors.fill: parent
        visible: App.ui.overlay === "outputs"
    }

    SettingsOverlay {
        anchors.fill: parent
        visible: App.ui.overlay === "settings"
    }

    AlertsOverlay {
        anchors.fill: parent
        visible: App.ui.overlay === "alerts"
    }

    BibleBrowser {
        anchors.fill: parent
    }

    Rectangle {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 84
        width: toastText.implicitWidth + 40
        height: 42
        radius: 21
        color: Design.surface3
        border.width: 1
        border.color: Design.borderSubtle
        visible: opacity > 0
        opacity: 0

        Behavior on opacity { NumberAnimation { duration: 160 } }

        Text {
            id: toastText
            anchors.centerIn: parent
            text: App.message
            color: Design.textPrimary
            font.family: Design.uiFamily
            font.pixelSize: 12
        }
    }

    Timer {
        id: toastTimer
        interval: 2600
        onTriggered: App.notify("")
    }

    Connections {
        target: App
        function onMessageChanged() {
            if (App.message !== "") {
                toast.opacity = 1
                toastTimer.restart()
            } else {
                toast.opacity = 0
            }
        }
    }

    StartupOverlay {
        anchors.fill: parent
    }

    Shortcut {
        sequence: "Alt+L"
        onActivated: App.goLive()
    }

    Shortcut {
        sequence: "Alt+B"
        onActivated: App.blackAll()
    }

    Shortcut {
        sequence: "Alt+C"
        onActivated: App.clearAll()
    }

    Shortcut {
        sequence: "Ctrl+S"
        onActivated: if (App.themes.activeTheme.dirty) App.saveTheme()
    }

    Shortcut {
        sequence: "Escape"
        onActivated: {
            if (App.ui.overlay !== "")
                App.ui.closeOverlay()
            else
                App.exitFullScreens()
        }
    }
}
