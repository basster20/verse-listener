import QtQuick
import QtQuick.Controls
import "../components"

/* VSL "Live display": on-air verse tinted --brand-800 with an accent rule. */
PanelFrame {
    id: root

    title: "Live display"

    empty: list.count === 0
    emptyIcon: "present"
    emptyTitle: "Nothing live yet"
    emptyHint: "Verses sent live stay here, ready to present again."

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
                color: row.active ? Design.accentSoft
                     : rowArea.containsMouse ? Design.surface1 : "transparent"
                Behavior on color { ColorAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }
            }

            // On-air marker: a 3 px accent bar on the leading edge instead of
            // a full-width rule.
            Rectangle {
                visible: row.active
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                anchors.topMargin: 10
                anchors.bottomMargin: 10
                width: 3
                radius: 1.5
                color: Design.accent
            }

            Rectangle {
                anchors.bottom: parent.bottom
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.leftMargin: Design.panelPadding
                anchors.rightMargin: Design.panelPadding
                height: 1
                color: Design.surface1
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
                    font.pixelSize: Design.fontCaption
                    font.weight: Font.Medium
                }

                Text {
                    width: parent.width
                    text: row.modelData.text
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontLabel
                    lineHeight: 1.6
                    wrapMode: Text.WordWrap
                }
            }

            MouseArea {
                id: rowArea
                anchors.fill: parent
                hoverEnabled: true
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
