// modRichPresence — Discord Rich Presence Memory Block
//
// Attaches a CRichPresenceBlock to the CR4Player instance.
// Python scans process memory for the magic signature 0x57335250 ("W3RP")
// and reads the 5 int32 values that immediately follow it.
//
// Memory layout (after vtable ptr of CRichPresenceBlock):
//   +0x00  magic      = 1462981200  (0x57335250)  ← Python scans for this
//   +0x04  area       = EAreaName enum value
//   +0x08  difficulty = EDifficultyMode enum value
//   +0x0C  level      = player level 1-200
//   +0x10  timeH      = in-game hour 0-23
//   +0x14  timeM      = in-game minute 0-59
//
// Values are refreshed every 5 seconds via TickRichPresence timer,
// so area is always current even if OnSpawned fires during loading (area=0).

class CRichPresenceBlock
{
    var magic      : int;
    var area       : int;
    var difficulty : int;
    var level      : int;
    var timeH      : int;
    var timeM      : int;
}

@addField(CR4Player)
var m_richPresence : CRichPresenceBlock;

@addMethod(CR4Player)
function _UpdateRichPresenceBlock()
{
    var gt : GameTime;

    if ( !m_richPresence )
        return;

    gt = theGame.GetGameTime();

    m_richPresence.area       = (int)theGame.GetCommonMapManager().GetCurrentArea();
    m_richPresence.difficulty = (int)theGame.GetDifficultyLevel();
    m_richPresence.level      = GetLevel();
    m_richPresence.timeH      = GameTimeHours( gt );
    m_richPresence.timeM      = GameTimeMinutes( gt ) % 60;
}

@addMethod(CR4Player)
timer function TickRichPresence( dt : float, id : int )
{
    _UpdateRichPresenceBlock();
}

@wrapMethod(CR4Player)
function OnSpawned( spawnData : SEntitySpawnData )
{
    wrappedMethod( spawnData );

    if ( !m_richPresence )
    {
        m_richPresence       = new CRichPresenceBlock in this;
        m_richPresence.magic = 1462981200;
    }

    _UpdateRichPresenceBlock();
    AddTimer( 'TickRichPresence', 5.0, true );
}
