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

    Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

    // The interface scale follows the operator window in 0.05 steps
    // (vsl.application.design.scale_for_viewport).
    onWidthChanged: Design.setViewport(width, height)
    onHeightChanged: Design.setViewport(width, height)
    Component.onCompleted: Design.setViewport(width, height)

    Navbar {
        id: navbar
        width: parent.width
        // Room for the scaled 42 px tool buttons with the original 11 px
        // breathing space above and below.
        height: Math.max(64, Math.round(42 * Design.uiScale) + 22)
    }

    /*
     * The broadcast canvas now lives in its own off-screen window (see
     * vsl.outputs.renderer.BroadcastRenderer), so minimizing or hiding this
     * operator window cannot stop NDI rendering.
     */

    // N-1.16 workspace transition: the entering workspace fades in while it
    // rises 6 px.  A transform moves the rendered surface only, so the
    // workspace is not re-laid out on every animation frame.
    ScripturesWorkspace {
        id: scripturesWorkspace
        anchors.top: navbar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        visible: App.ui.feature === "scriptures"
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Design.motionPage; easing.type: Easing.OutCubic } }
        transform: Translate {
            y: scripturesWorkspace.visible ? 0 : 6
            Behavior on y { NumberAnimation { duration: Design.motionPage; easing.type: Easing.OutQuint } }
        }
    }

    SlidesWorkspace {
        id: slidesWorkspace
        anchors.top: navbar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        visible: App.ui.feature === "slides"
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Design.motionPage; easing.type: Easing.OutCubic } }
        transform: Translate {
            y: slidesWorkspace.visible ? 0 : 6
            Behavior on y { NumberAnimation { duration: Design.motionPage; easing.type: Easing.OutQuint } }
        }
    }

    DesignerWorkspace {
        id: designerWorkspace
        anchors.top: navbar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        visible: App.ui.feature === "themes"
        opacity: visible ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Design.motionPage; easing.type: Easing.OutCubic } }
        transform: Translate {
            y: designerWorkspace.visible ? 0 : 6
            Behavior on y { NumberAnimation { duration: Design.motionPage; easing.type: Easing.OutQuint } }
        }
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
        height: Math.round(40 * Design.uiScale)
        radius: 20
        color: Design.surface3
        border.width: 1
        border.color: Design.buttonBorder
        visible: opacity > 0
        opacity: 0

        // Slides up 10 px as it appears, back down as it leaves.
        transform: Translate {
            y: toast.opacity > 0.5 ? 0 : 10
            Behavior on y { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutQuint } }
        }
        Behavior on opacity { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutCubic } }

        Text {
            id: toastText
            anchors.centerIn: parent
            text: App.message
            color: Design.textPrimary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontLabel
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

    // Present the next verse waiting in the queue (a list of references the
    // preacher gave in one breath fills it).
    Shortcut {
        sequence: "Alt+N"
        onActivated: App.presentNextQueued()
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
