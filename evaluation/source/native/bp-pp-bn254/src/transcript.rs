use ark_bn254::{G1Projective as ProjectivePoint, Fr as Scalar};
use ark_ec::CurveGroup;
use ark_ff::{PrimeField, Zero};
use ark_serialize::CanonicalSerialize;
use merlin::Transcript;
pub fn app_point(label: &'static [u8], p: &ProjectivePoint, t: &mut Transcript) {
 let mut b=Vec::new();p.into_affine().serialize_compressed(&mut b).unwrap();t.append_message(label,&b);
}
pub fn get_challenge(label: &'static [u8], t: &mut Transcript) -> Scalar {
 loop {let mut b=[0u8;64];t.challenge_bytes(label,&mut b);let s=Scalar::from_be_bytes_mod_order(&b);if !s.is_zero(){return s;}}
}
