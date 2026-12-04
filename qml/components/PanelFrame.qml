import QtQuick
import QtQuick.Controls

/*
 * Shared workspace panel used by VSL:
 *
 *   "flex h-full min-h-0 flex-col rounded-[4px] bg-[var(--dark-150)]
 *    border border-solid border-[var(--dark-250)]"
 *   header: "flex h-[57px] items-center justify-between border-b
 *            border-[var(--dark-250)] px-[16px]"
 *   title:  "text-[14px] font-medium tracking-[-0.42px] leading-none"
 *
 * So the VSL surface is flat: one background, one 1 px boundary, a 4 px
 * corner radius and no shadow, gradient or top highlight. VSL used to stack a
 * shadow, a vertical gradient and an inner highlight on every panel; those were
 * invented depth that the VSL shell does not have, and they made nested
 * panels muddy at 125% display scaling.
 *
 * Colours stay palette tokens, so all five themes share the geometry.
 */
Rectangle {
    id: root

    property string title: ""
    property bool showHeader: true
    property bool showFooter: false
    property int headerHeight: Design.panelHeaderHeight
    // VSL panels do not all share one header height: the transcript and
    // Main Output headers are 57 px, Recent detections and Queue are 54 px
    // (py-[20px] around a 14 px title) and Preview is 47 px. The inset is
    // subtracted so Compact keeps scaling every header down by the same step.
    property int headerInset: 0
    readonly property int resolvedHeaderHeight: Math.max(36, headerHeight - headerInset)
    property int footerHeight: Design.panelFooterHeight
    property int padding: Design.panelPadding

    default property alias body: bodyItem.data
    property alias headerRight: rightSlot.data
    // Slot immediately right of the panel title, matching the VSL
    // `gap-[8px]` title row (used by the transcript level meter).
    property alias headerAfterTitle: afterTitleSlot.data
    property alias footer: footerSlot.data

    color: Design.bgPanel
    radius: 4
    border.width: 1
    border.color: Design.borderSubtle
    clip: true

    // Theme switches ease the surface instead of snapping; 150 ms matches the
    // VSL transition duration used throughout the shell.
    Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }
    Behavior on border.color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }

    Item {
        id: header

        width: parent.width
        height: root.showHeader ? root.resolvedHeaderHeight : 0
        visible: root.showHeader

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: Design.borderSubtle
        }

        // VSL title row: `gap-[8px]` between the title and whatever
        // follows it (the transcript level meter). Laid out as one row so the
        // title never binds its own right edge to the slot that follows it.
        Row {
            id: titleRow
            anchors.left: parent.left
            anchors.leftMargin: root.padding
            anchors.verticalCenter: parent.verticalCenter
            // No extra gap before the right slot: at the 1280-logical reference
            // width the VSL header fits the title and its meter exactly,
            // and an invented 8 px reservation truncated "Live transcript".
            width: Math.max(0, header.width - root.padding * 2 - rightSlot.width)
            spacing: 8

            Text {
                id: titleText
                width: Math.min(implicitWidth,
                                Math.max(0, titleRow.width - afterTitleSlot.width
                                         - (afterTitleSlot.width > 0 ? titleRow.spacing : 0)))
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                color: Design.textPrimary
                // VSL: 14 px, medium, tracking -0.42 px, leading none.
                font.family: Design.uiFamily
                font.pixelSize: 14
                font.weight: Font.Medium
                font.letterSpacing: -0.42
                elide: Text.ElideRight

                MouseArea {
                    id: titleHover
                    anchors.fill: parent
                    acceptedButtons: Qt.NoButton
                    hoverEnabled: true
                }
                ToolTip.visible: titleHover.containsMouse && titleText.truncated
                ToolTip.text: root.title
                ToolTip.delay: 500
            }

            Row {
                id: afterTitleSlot
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8
            }
        }

        Row {
            id: rightSlot
            anchors.right: parent.right
            anchors.rightMargin: root.padding
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
        }
    }

    Item {
        id: bodyItem

        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: root.showFooter ? footerArea.top : parent.bottom
        clip: true
    }

    Item {
        id: footerArea

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: root.showFooter ? root.footerHeight : 0
        visible: root.showFooter

        Rectangle {
            anchors.top: parent.top
            width: parent.width
            height: 1
            color: Design.borderSubtle
        }

        Item {
            id: footerSlot
            anchors.fill: parent
        }
    }
}
