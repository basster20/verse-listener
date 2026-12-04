import QtQuick
import QtQuick.Controls
import "../components"

/* VSL "Live display": on-air verse tinted --brand-800 with an accent rule. */
PanelFrame {
    id: root

    title: "Live display"

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        model: App.workspace.liveVerses
        boundsBehavior: Flickable.StopAtBounds

        ScrollBar.vertical: VslScrollBar { }

        delegate: Item {
            id: row
            required property var modelData
            required property int index

            readonly property bool active: index === 0

            width: list.width
            height: textColumn.height + 40

            Rectangle {
                anchors.fill: parent
                color: row.active ? Design.accentSoft : "transparent"
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: row.active ? 1 : 1
                color: row.active ? Design.accent : Design.surface2
            }

            Column {
                id: textColumn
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
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: 12
                    lineHeight: 1.6
                    wrapMode: Text.WordWrap
                }
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: App.presentManualRow(row.modelData)
            }
        }
    }

    // The VSL Live display has no empty-state copy; the surface stays
    // blank and the purpose is carried by the accessible description.
    Accessible.name: "Live display"
    Accessible.description: "Empty. Verses sent live appear here, ready to re-present or highlight."
}
