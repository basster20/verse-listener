import QtQuick
import QtQuick.Controls
import "../components"

/* VSL queue panel: verses waiting to be presented. */
PanelFrame {
    id: root

    title: "Queue"
    // VSL header: pb-[20px] px-[16px] inside a py-[20px] panel = 54 px.
    headerInset: 3

    headerRight: Item {
        width: clearLabel.implicitWidth + clearIcon.width + 8
        height: 20

        Icon {
            id: clearIcon
            name: "close"
            size: 12
            color: Design.textPrimary
            anchors.verticalCenter: parent.verticalCenter
        }

        Text {
            id: clearLabel
            anchors.left: clearIcon.right
            anchors.leftMargin: 4
            anchors.verticalCenter: parent.verticalCenter
            text: "Clear all"
            color: Design.textPrimary
            font.family: Design.uiFamily
            font.pixelSize: 12
            font.weight: Font.Medium
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: App.workspace.clearQueue()
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        model: App.workspace.queue
        boundsBehavior: Flickable.StopAtBounds

        ScrollBar.vertical: VslScrollBar { }

        delegate: Item {
            id: row
            required property var modelData

            width: list.width
            height: queueColumn.height + 40

            Column {
                id: queueColumn
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.leftMargin: Design.panelPadding
                anchors.rightMargin: Design.panelPadding
                anchors.topMargin: Design.panelPadding + 4
                spacing: 6

                Text {
                    width: parent.width
                    text: row.modelData.reference.toUpperCase()
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: 10
                    font.weight: Font.Medium
                }

                Text {
                    width: parent.width
                    text: row.modelData.text
                    color: Design.textSecondary
                    font.family: Design.uiFamily
                    font.pixelSize: 12
                    lineHeight: 1.6
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: Design.surface2
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: App.presentManualRow(row.modelData)
            }
        }
    }

    // Blank like the VSL queue surface; the purpose lives in the
    // accessible description rather than as painted instructions.
    Accessible.name: "Queue"
    Accessible.description: "Empty. Verses added from detections wait here."
}
