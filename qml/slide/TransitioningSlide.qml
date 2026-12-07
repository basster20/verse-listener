import QtQuick

/*
 * The shared presentation composition with a deliberate crossfade between
 * content states. Both layers are the same Slide component and the same theme
 * object; the outgoing verse stays fully composed underneath while the
 * incoming verse fades over it, so neither the operator preview nor NDI ever
 * sees an empty or black intermediate frame.
 *
 * VSL transitions are CSS opacity transitions; the exact duration
 * is not present in the VSL window captures, so 240 ms OutCubic is the
 * documented VSL match.
 */
Item {
    id: root

    property var theme: null
    property string text: ""
    property string reference: ""
    property bool showReference: true
    property int duration: 240

    property string frontText: ""
    property string frontReference: ""
    property string backText: ""
    property string backReference: ""
    property real progress: 1

    // The designer's selection frame reads the composition's measured text box
    // from the outgoing layer, which is geometrically identical to the incoming
    // one.
    readonly property real textBoxX: front.textBoxX
    readonly property real textBoxY: front.textBoxY
    readonly property real textBoxWidth: front.textBoxWidth
    readonly property real textBoxHeight: front.textBoxHeight

    function snap() {
        root.frontText = root.text
        root.frontReference = root.reference
        root.backText = root.text
        root.backReference = root.reference
        root.progress = 1
    }

    function advance() {
        // Compare with the layer being faded *to*. Comparing with the outgoing
        // layer dropped an A -> B -> A change made inside one fade, leaving B
        // on screen while A was the live content.
        if (root.text === root.backText && root.reference === root.backReference)
            return
        // If a previous fade is still running, settle it first so a rapid
        // next/previous cannot leave a half-blended stale layer behind.
        root.frontText = root.backText
        root.frontReference = root.backReference
        root.backText = root.text
        root.backReference = root.reference
        root.progress = 0
        fade.restart()
    }

    Component.onCompleted: snap()
    onTextChanged: advance()
    onReferenceChanged: advance()

    onProgressChanged: {
        if (root.progress >= 1) {
            root.frontText = root.backText
            root.frontReference = root.backReference
        }
    }

    NumberAnimation {
        id: fade
        target: root
        property: "progress"
        from: 0
        to: 1
        duration: root.duration
        easing.type: Easing.OutCubic
    }

    Slide {
        id: front
        anchors.fill: parent
        theme: root.theme
        text: root.frontText
        reference: root.frontReference
        showReference: root.showReference
    }

    Slide {
        anchors.fill: parent
        theme: root.theme
        text: root.backText
        reference: root.backReference
        showReference: root.showReference
        opacity: root.progress
    }
}
