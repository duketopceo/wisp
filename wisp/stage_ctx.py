

class TurnCtx:
    def __init__(self, cfg, state, wait_for_choice, wav, interrupted, sp,
                 turn, token, speculative, secs, model):
        self.cfg = cfg
        self.state = state                                              
        self.wait_for_choice = wait_for_choice
        self.wav = wav
        self.interrupted = interrupted
        self.sp = sp                                     
        self.turn = turn
        self.token = token                                      
        self.speculative = speculative
        self.secs = secs
        self.model = model
                 
        self.text = ""
        self.typed = ""                                                                 
        self.voice_text = ""
        self.voice_lang = ""
        self.lang = ""                                                           
                 
        self.harness = None
        self.context = ""
        self.detail = ""
        self.shot_b64 = None
        self.blind = None                                                     
        self.session_text = ""
        self.doc_text = ""                                                
        self.scribble_hint = ""                                             
        self.tutor_text = ""                                     
        self.selection_text = ""                                        
        self.clip_image = ""                                             
        self.app = ""                                             
        self.corr = None
               
        self.answers = {}
                 
        self.result = ""
               
        self.speaker = None
        self.reply = ""
