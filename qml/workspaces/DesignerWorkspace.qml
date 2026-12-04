import QtQuick
import "../panels"

/* Theme Designer workspace: the VSL designer header over its three columns. */
Item {
    id: root

    // Below the desktop width, keep a usable stage instead of letting the
    // fixed 396 + 460 px side columns overlap it (and each other). The
    // reference and 1280 px layouts retain the VSL widths exactly.
    readonly property int stageMinWidth: 260
    // One compact calculation feeds both columns; previously each width was
    // a separate binding that depended on the other.
    readonly property var columns: {
        if (width >= 1180)
            return [Design.libraryWidth, Design.inspectorWidth]
        const inspector = Math.min(
            Design.inspectorWidth,
            Math.max(300, width - Design.libraryWidth - stageMinWidth))
        const library = Math.min(
            Design.libraryWidth,
            Math.max(220, width - inspector - stageMinWidth))
        return [library, inspector]
    }
    readonly property int libraryWidth: columns[0]
    readonly property int inspectorWidth: columns[1]

    DesignerHeader {
        id: header
        width: parent.width
        height: Design.compactWorkspace ? 72 : 86
    }

    Row {
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        ThemeLibrary {
            width: root.libraryWidth
            height: parent.height
        }

        PreviewStage {
            width: parent.width - root.libraryWidth - (App.ui.inspectorOpen ? root.inspectorWidth : 0)
            height: parent.height
        }

        Inspector {
            width: root.inspectorWidth
            height: parent.height
            visible: App.ui.inspectorOpen
        }
    }
}
