import QtQuick

/*
 * The one Scripture composition. The operator preview, the theme thumbnails and
 * both output windows instantiate this same component with the same live theme
 * object, so what the operator sees is what the outputs draw.
 *
 * Geometry is expressed in fractions of the item and typography is scaled from
 * the 1920x1080 reference frame, so resizing or changing aspect ratio never
 * stretches a fixed-resolution composition.
 */
Item {
    id: root

    property var theme: null
    property string text: ""
    property string reference: ""
    property bool showReference: true

    readonly property real unit: height / 1080
    readonly property real gap: root.theme ? root.theme.refGap * root.unit : 0
    readonly property real areaWidth: root.width * (root.theme ? root.theme.contentWidth : 0.84)
    readonly property real areaHeight: root.height * (root.theme ? root.theme.textAreaHeight : 0.78)
    readonly property real areaX: (root.width - root.areaWidth) / 2
    readonly property real areaY: {
        if (!root.theme)
            return (root.height - root.areaHeight) / 2
        if (root.theme.verticalAlign === 0)
            return root.height * 0.06
        if (root.theme.verticalAlign === 2)
            return root.height - root.areaHeight - root.height * 0.06
        return (root.height - root.areaHeight) / 2
    }

    // Computed text box in slide-local pixels; the preview draws its selection
    // frame from these values and the inspector shows them as X/Y/W/H.
    readonly property real textBoxX: textArea.x
    readonly property real textBoxY: textArea.y
    readonly property real textBoxWidth: textArea.width
    readonly property real textBoxHeight: textArea.height

    function horizontalAlignment(value) {
        if (value === 0)
            return Text.AlignLeft
        if (value === 2)
            return Text.AlignRight
        return Text.AlignHCenter
    }

    BackgroundLayer {
        anchors.fill: parent
        theme: root.theme
    }

    Item {
        id: textArea
        x: root.areaX
        y: root.areaY
        width: root.areaWidth
        height: root.areaHeight

        Item {
            id: block
            width: parent.width
            height: verseText.height + (refText.visible ? refText.height + root.gap : 0)
            anchors.verticalCenter: parent.verticalCenter

            FitText {
                id: verseText
                objectName: "verseText"
                width: parent.width
                text: root.text
                family: root.theme ? root.theme.resolvedFontFamily : "Sans Serif"
                baseSize: root.theme ? root.theme.fontSize * root.unit : 40
                weight: root.theme ? root.theme.fontWeight : Font.Normal
                color: root.theme ? root.theme.textColor : "#ffffff"
                alignment: root.theme ? root.horizontalAlignment(root.theme.textAlignment) : Text.AlignHCenter
                lineHeight: root.theme ? root.theme.lineSpacing : 1.2
                letterSpacing: root.theme ? root.theme.letterSpacing * root.unit : 0
                capitalization: root.theme ? root.theme.textCase : Text.MixedCase
                maxHeight: Math.max(12, textArea.height - (refText.visible ? refText.height + root.gap : 0))
                minSize: Math.max(4, baseSize * 0.4)
                shadowEnabled: root.theme ? root.theme.shadowEnabled : false
                shadowColor: root.theme ? root.theme.shadowColor : "#000000"
                shadowOpacity: root.theme ? root.theme.shadowOpacity : 0
                shadowOffsetX: root.theme ? root.theme.shadowOffsetX * root.unit : 0
                shadowOffsetY: root.theme ? root.theme.shadowOffsetY * root.unit : 0
                y: (root.theme && root.theme.refPosition === 1 && refText.visible)
                   ? refText.height + root.gap : 0
            }

            FitText {
                id: refText
                objectName: "referenceText"
                width: parent.width
                visible: root.showReference && root.reference.length > 0
                text: root.reference
                family: root.theme ? root.theme.resolvedRefFamily : "Sans Serif"
                baseSize: root.theme ? root.theme.refSize * root.unit : 20
                weight: root.theme ? root.theme.refWeight : Font.Medium
                color: root.theme ? root.theme.refColor : "#ffffff"
                alignment: root.theme ? root.horizontalAlignment(root.theme.textAlignment) : Text.AlignHCenter
                lineHeight: 1.15
                letterSpacing: 0
                capitalization: Text.MixedCase
                maxHeight: Math.max(10, textArea.height * 0.32)
                minSize: Math.max(4, baseSize * 0.45)
                shadowEnabled: root.theme ? root.theme.shadowEnabled : false
                shadowColor: root.theme ? root.theme.shadowColor : "#000000"
                shadowOpacity: root.theme ? root.theme.shadowOpacity : 0
                shadowOffsetY: root.theme ? root.theme.shadowOffsetY * root.unit : 0
                y: (root.theme && root.theme.refPosition === 1) ? 0 : verseText.height + root.gap
            }
        }
    }
}
