import QtQuick
import QtQuick.Controls
import "."

/*
 * One output window. It shows the shared program canvas scaled to fit, with
 * black bars instead of stretching: the composition inside keeps the configured
 * output resolution's aspect ratio whatever shape the window or display is.
 * `channel.mode` still decides whether the canvas draws the presentation.
 */
Rectangle {
    id: root

    color: "#000000"
    property var outputChannel: channel

    BroadcastCanvas {
        id: canvas
        objectName: "outputCanvas"
        anchors.centerIn: parent
        channel: root.outputChannel
        readonly property real fitScale: Math.min(
            root.width / Math.max(1, canvas.width),
            root.height / Math.max(1, canvas.height)
        )
        scale: canvas.fitScale
        transformOrigin: Item.Center
    }

    Rectangle {
        visible: App.ui.debugHud
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: 16
        width: hud.implicitWidth + 22
        height: 32
        radius: 8
        color: "#99000000"
        border.width: 1
        border.color: "#33ffffff"

        Text {
            id: hud
            anchors.centerIn: parent
            text: root.outputChannel.label + " · " + root.outputChannel.mode + " · rev " + App.presentation.revision
            color: "#ffffff"
            font.family: Design.uiFamily
            font.pixelSize: 11
        }
    }

    Shortcut {
        sequence: "Escape"
        onActivated: {
            var state = App.outputs.viewState(root.outputChannel.channelId)
            if (state && state.fullScreen)
                App.outputs.setFullScreen(root.outputChannel.channelId, false)
        }
    }

    Shortcut {
        sequence: "F11"
        onActivated: App.outputs.toggleFullScreen(root.outputChannel.channelId)
    }
}
